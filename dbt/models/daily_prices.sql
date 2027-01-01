-- The query of references/spine.md, of each security's day only the newest capture, and beside the
-- provider's adjusted close one of our own. The table is built whole on every run, so it says what
-- bronze and the register say today. references/silver.md says how the adjusted close is made.
{{ config(materialized='table', order_by='(security_id, date)') }}

{#- A day that was first fetched this soon after it is one that the daily run fetched, together with the
    splits and dividends of every day after it. So we hold them all, and its own close is the base.
    It has to stay below the 10 weekdays that the daily run looks back. -#}
{%- set days_until_history = 7 %}
{#- The provider can take up a split or dividend days after its day, so an older price may lack one of the
    days before it was fetched. These are as many as the daily run looks back. PRICES_IN_DOUBT in
    core/poros/warehouse/management/comparing.py is the same number. -#}
{%- set days_in_doubt = 14 %}
{%- set new_york = "'America/New_York'" %}

-- Also the days on which the security was no member: a dividend is set against the close before it.
WITH picked AS (
    SELECT
        code.security_id AS security_id,
        price.date AS date,
        price.open AS open,
        price.high AS high,
        price.low AS low,
        price.close AS close,
        price.volume AS volume,
        price.adjusted_close AS provider_adjusted_close,
        price.arrived_at AS arrived_at,
        toDate(min(price.arrived_at) OVER (PARTITION BY code.security_id, price.date), {{ new_york }})
            <= price.date + {{ days_until_history }} AS from_close
    FROM {{ source('eodhd_raw', 'daily_prices') }} AS price
    JOIN {{ source('reference', 'security_codes') }} AS code
        ON code.code = price.code
        AND code.arrived_since <= price.arrived_at AND price.arrived_at < code.arrived_until
    WHERE code.security_id IN (
        SELECT security_id FROM {{ source('reference', 'universe_members') }}
        WHERE universe IN ('{{ var("universes") | join("', '") }}')
    )
    -- Two rows of one capture both stay, so that the check for a double row sees them.
    QUALIFY price.arrived_at = max(price.arrived_at) OVER (PARTITION BY code.security_id, price.date)
),

-- An event from before this is taken to be in every value of the provider's.
event AS (
    SELECT * FROM ({{ price_events() }})
    WHERE ex_day >= (
        SELECT toDate(min(arrived_at), {{ new_york }}) - {{ days_in_doubt }}
        FROM {{ source('eodhd_raw', 'daily_prices') }}
    )
),

answer AS (
    SELECT security_id, ex_day, argMax(held_since, settled_at) AS held_since, count() AS answers
    FROM {{ source('reference', 'provider_adjustments') }}
    GROUP BY security_id, ex_day
),

-- What each event multiplies the prices before it by. An old share at the close before is worth its new
-- shares and the dividend, which is taken as paid on a new share. One that cannot be used gives 0, which
-- the checks refuse.
factors AS (
    SELECT
        event.security_id AS security_id,
        event.ex_day AS ex_day,
        event.events AS events,
        if(
            event.usable,
            greatest(event.split_factor - divideDecimal(event.cash, assumeNotNull(before.close), 36), toDecimal256(0, 36)),
            toDecimal256(0, 36)
        ) AS factor,
        answer.answers > 0 AS settled,
        -- From when on the provider's own value held it. Without an answer that is a guess: from that
        -- day's close.
        if(
            settled,
            answer.held_since,
            toTimeZone(toDateTime64(concat(toString(event.ex_day), ' 16:00:00'), 6, {{ new_york }}), 'UTC')
        ) AS held_since
    FROM event
    -- Without a close before it there is no price that it changes.
    ASOF JOIN (SELECT security_id, date, close FROM picked WHERE close > 0) AS before
        ON before.security_id = event.security_id AND before.date < event.ex_day
    LEFT JOIN answer ON answer.security_id = event.security_id AND answer.ex_day = event.ex_day
),

-- Newest event first. What came after a price's base is always the newest of its security's events, so
-- those products are made once here, and not for each price.
of_security AS (
    SELECT
        security_id,
        arrayReverseSort(groupArray((ex_day, held_since, settled, events, factor))) AS list,
        -- Of the first no events, of the first one, and so on.
        arrayMap(
            many -> arrayFold(
                (product, one) -> multiplyDecimal(product, one.5, 36),
                arraySlice(list, 1, many),
                toDecimal256(1, 36)
            ),
            range(length(list) + 1)
        ) AS products,
        arrayMap(many -> arraySum(one -> one.4, arraySlice(list, 1, many)), range(length(list) + 1)) AS counts
    FROM factors
    GROUP BY security_id
),

-- Each price with the events that its base does not hold: those after the base, and of the days before an
-- old price was fetched those that the provider had not taken up. An older one can be missing while a
-- newer one is held, so these are multiplied for each price. Nearly every price has none.
based AS (
    SELECT
        picked.*,
        if(picked.from_close, picked.date, toDate(picked.arrived_at, {{ new_york }})) AS base_day,
        arrayCount(one -> one.1 > base_day, of_security.list) AS later,
        arrayFilter(
            one -> NOT picked.from_close AND one.1 > picked.date
                AND one.1 <= base_day AND one.1 >= base_day - {{ days_in_doubt }},
            of_security.list
        ) AS recent,
        arrayFilter(one -> one.2 > picked.arrived_at, recent) AS not_held,
        arrayExists(one -> NOT one.3, recent) AS in_doubt,
        arrayFold(
            (product, one) -> multiplyDecimal(product, one.5, 36),
            not_held,
            if(later = 0, toDecimal256(1, 36), of_security.products[later + 1])
        ) AS factor,
        if(later = 0, 0, of_security.counts[later + 1]) + arraySum(one -> one.4, not_held) AS events_since,
        arrayFirstIndex(one -> one.1 = picked.date, of_security.list) AS own_event,
        if(own_event = 0, toDecimal256(1, 36), of_security.list[own_event].5) AS event_factor
    FROM picked
    LEFT JOIN of_security ON of_security.security_id = picked.security_id
)

SELECT
    based.security_id AS security_id,
    based.date AS date,
    based.open AS open,
    based.high AS high,
    based.low AS low,
    based.close AS close,
    based.volume AS volume,
    CAST(
        round(
            multiplyDecimal(
                if(based.from_close, based.close, based.provider_adjusted_close), based.factor, 36
            ),
            18
        ),
        'Nullable(Decimal(38, 18))'
    ) AS adjusted_close,
    based.provider_adjusted_close AS provider_adjusted_close,
    CAST(
        multiIf(based.from_close, 'close', based.in_doubt, 'provider_in_doubt', 'provider'),
        'LowCardinality(String)'
    ) AS adjusted_from,
    toUInt32(based.events_since) AS events_since,
    CAST(round(based.event_factor, 18) AS Decimal(38, 18)) AS event_factor,
    based.arrived_at AS arrived_at
FROM based
JOIN {{ source('reference', 'universe_members') }} AS member
    ON member.security_id = based.security_id AND member.universe IN ('{{ var("universes") | join("', '") }}')
    AND member.day_since <= based.date AND based.date < member.day_until
-- The join to the members gives a row once for each universe that the security is in on the day, and
-- one of them is kept.
QUALIFY member.universe = min(member.universe) OVER (PARTITION BY based.security_id, based.date)
