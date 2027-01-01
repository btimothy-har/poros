{#- One row for each security and day on which it split or went without a dividend, for the securities
    of the universes. Of a day that was captured more than once, the newest capture's rows count, and
    of rows that say the same, one. `usable` is false where a ratio, an amount or the day cannot be
    read, and `written` says what was sent. All numbers are decimals. -#}
{% macro price_events() %}
{#- Two numbers above zero or not, as in `2.000000/1.000000`, and short enough for the type. -#}
{%- set ratio = '^[0-9]{1,18}([.][0-9]{1,18})?/[0-9]{1,18}([.][0-9]{1,18})?$' -%}
SELECT
    security_id,
    ex_day,
    -- Old shares for a new one. Two different splits on one day cannot be told apart from a mistake.
    if(countIf(kind = 'split') = 0, toDecimal256(1, 36), anyIf(value, kind = 'split')) AS split_factor,
    sumIf(value, kind = 'dividend') AS cash,
    min(readable) AND countIf(kind = 'split') <= 1 AS usable,
    uniqExact(kind) AS events,
    arrayStringConcat(arraySort(groupArray(concat(kind, ' ', written))), ', ') AS written
FROM (
    SELECT DISTINCT security_id, ex_day, kind, written, value, readable
    FROM (
        SELECT
            code.security_id AS security_id,
            ifNull(split.date, split.session) AS ex_day,
            'split' AS kind,
            split.arrived_at AS arrived_at,
            ifNull(split.split, 'without a ratio') AS written,
            match(written, '{{ ratio }}') AS is_ratio,
            toDecimal256(if(is_ratio, splitByChar('/', written)[1], '0'), 18) AS new_shares,
            toDecimal256(if(is_ratio, splitByChar('/', written)[2], '0'), 18) AS old_shares,
            divideDecimal(old_shares, if(new_shares = 0, toDecimal256(1, 18), new_shares), 36) AS value,
            split.date IS NOT NULL AND new_shares > 0 AND old_shares > 0 AS readable
        FROM {{ source('eodhd_raw', 'splits') }} AS split
        JOIN {{ source('reference', 'security_codes') }} AS code
            ON code.code = split.code
            AND code.arrived_since <= split.arrived_at AND split.arrived_at < code.arrived_until

        UNION ALL

        SELECT
            code.security_id AS security_id,
            ifNull(paid.date, paid.session) AS ex_day,
            'dividend' AS kind,
            paid.arrived_at AS arrived_at,
            -- As it was paid. `dividend` beside it is adjusted for the splits up to the fetch.
            concat(
                ifNull(toString(paid.unadjustedValue), 'without an amount'), ' ',
                ifNull(toString(paid.currency), 'without a currency')
            ) AS written,
            0 AS is_ratio,
            toDecimal256(0, 18) AS new_shares,
            toDecimal256(0, 18) AS old_shares,
            toDecimal256(ifNull(paid.unadjustedValue, 0), 36) AS value,
            paid.date IS NOT NULL AND ifNull(paid.unadjustedValue, 0) > 0
                AND ifNull(toString(paid.currency), '') = 'USD' AS readable
        FROM {{ source('eodhd_raw', 'dividends') }} AS paid
        JOIN {{ source('reference', 'security_codes') }} AS code
            ON code.code = paid.code
            AND code.arrived_since <= paid.arrived_at AND paid.arrived_at < code.arrived_until
    )
    WHERE security_id IN (
        SELECT security_id FROM {{ source('reference', 'universe_members') }}
        WHERE universe IN ('{{ var("universes") | join("', '") }}')
    )
    QUALIFY arrived_at = max(arrived_at) OVER (PARTITION BY security_id, ex_day, kind)
)
GROUP BY security_id, ex_day
{% endmacro %}
