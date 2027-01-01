-- A calendar that ends before the year in which it was captured was cut short, or was not read.
SELECT session
FROM (
    SELECT session FROM {{ source('eodhd_raw', 'exchange_holidays') }} ORDER BY arrived_at DESC LIMIT 1
)
WHERE toYear(session) NOT IN (SELECT toYear(date) FROM {{ ref('trading_days') }} WHERE is_session)
