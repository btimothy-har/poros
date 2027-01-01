-- The query of references/spine.md, of each security's day only the newest capture, and beside the
-- provider's adjusted close one of our own. The table is built whole on every run, so it says what
-- bronze and the register say today. references/silver.md says how the adjusted close is made.
{{ config(materialized='table', order_by='(security_id, date)') }}

{#- A day that was first fetched this soon after it is one that the daily run fetched, together with the
    splits and dividends of every day after it. So we hold them all, and its own close is the base.
    It has to stay below the 10 weekdays that the daily run looks back. -#}
{%- set days_until_history = 7 %}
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

-- No event before the first prices that we fetched can be missing in any of them.
event AS (
    SELECT * FROM ({{ price_events() }})
    WHERE ex_day >= (
        SELECT toDate(min(arrived_at), {{ new_york }}) - {{ days_until_history }}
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
        -- From when on the provider's own value held it. Without an answer, from that day's close.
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

-- Newest event first. What a price's base does not hold is always the newest of its security's events,
-- because each was taken up on its own day. So the products are made once here, and not for each price.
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

-- Each price with how many events its base does not hold.
based AS (
    SELECT
        picked.*,
        arrayCount(
            one -> if(picked.from_close, one.1 > picked.date, one.2 > picked.arrived_at), of_security.list
        ) AS missing,
        arrayExists(
            one -> NOT one.3 AND one.1 = toDate(picked.arrived_at, {{ new_york }}), of_security.list
        ) AS in_doubt,
        if(missing = 0, toDecimal256(1, 36), of_security.products[missing + 1]) AS factor,
        if(missing = 0, 0, of_security.counts[missing + 1]) AS events_since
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
    based.arrived_at AS arrived_at
FROM based
JOIN {{ source('reference', 'universe_members') }} AS member
    ON member.security_id = based.security_id AND member.universe IN ('{{ var("universes") | join("', '") }}')
    AND member.day_since <= based.date AND based.date < member.day_until
-- The join to the members gives a row once for each universe that the security is in on the day, and
-- one of them is kept.
QUALIFY member.universe = min(member.universe) OVER (PARTITION BY based.security_id, based.date)
