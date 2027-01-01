-- One row for each of our securities and each period that it reports, as the newest capture that
-- held it has it. It says what is known now, and no replay may read it: bronze keeps every capture.
{{ config(materialized='table', order_by='(report_date, security_id)') }}

WITH rows AS (
    SELECT
        arrived_at,
        -- The provider's code without the ending of its market. Only US ones can be ours.
        substring(code, 1, length(code) - 3) AS bare_code,
        assumeNotNull(date) AS period_end,
        assumeNotNull(report_date) AS report_day,
        before_after_market,
        currency,
        estimate,
        actual
    FROM {{ source('eodhd_raw', 'earnings_calendar') }}
    -- A row without a period or a report day says nothing that the model can hold.
    WHERE endsWith(code, '.US') AND date IS NOT NULL AND report_date IS NOT NULL
),

-- One row for each capture that had the period, tied to our security by the code as the register
-- had it when the capture arrived. A period can be there more than once in a capture. The row with
-- an actual number is taken, then the later report day.
held AS (
    SELECT
        code.security_id AS security_id,
        rows.period_end AS period_end,
        rows.arrived_at AS arrived_at,
        rows.report_day AS report_day,
        rows.before_after_market AS before_after_market,
        rows.currency AS currency,
        rows.estimate AS estimate,
        rows.actual AS actual
    FROM rows
    JOIN {{ source('reference', 'security_codes') }} AS code
        ON code.code = rows.bare_code
        AND code.arrived_since <= rows.arrived_at AND rows.arrived_at < code.arrived_until
    ORDER BY
        security_id, period_end, arrived_at, actual IS NULL, report_day DESC,
        toString(tuple(before_after_market, currency, estimate, actual))
    LIMIT 1 BY security_id, period_end, arrived_at
),

latest AS (
    SELECT
        *,
        argMax(report_day, arrived_at) OVER (PARTITION BY security_id, period_end) AS present_day
    FROM held
),

-- The last capture that had another report day than the present one, or 1970 when none had.
changed AS (
    SELECT
        *,
        maxIf(arrived_at, report_day != present_day)
            OVER (PARTITION BY security_id, period_end) AS other_day_at
    FROM latest
),

periods AS (
    SELECT
        security_id,
        period_end,
        -- In a tuple, or argMax would pass over a null and take an older capture's value.
        argMax(tuple(report_day, before_after_market, currency, estimate, actual), arrived_at) AS newest,
        min(arrived_at) AS first_captured_at,
        minIf(arrived_at, arrived_at > other_day_at) AS report_day_since,
        max(arrived_at) AS last_captured_at
    FROM changed
    GROUP BY security_id, period_end
),

members AS (
    SELECT security_id, arraySort(groupArray(universe)) AS universes
    FROM {{ source('reference', 'universe_members') }}
    WHERE day_since <= toDate(now(), 'America/New_York') AND toDate(now(), 'America/New_York') < day_until
    GROUP BY security_id
)

SELECT
    periods.security_id AS security_id,
    periods.period_end AS period_end,
    periods.newest.1 AS report_date,
    periods.newest.2 AS before_after_market,
    periods.newest.3 AS currency,
    periods.newest.4 AS estimate,
    periods.newest.5 AS actual,
    members.universes AS universes,
    periods.first_captured_at AS first_captured_at,
    periods.report_day_since AS report_day_since,
    periods.last_captured_at AS last_captured_at
FROM periods
LEFT JOIN members ON members.security_id = periods.security_id
