-- A holiday whose day could not be typed would be called a session, and an early close would be missed.
WITH newest AS (
    SELECT session, arrived_at
    FROM {{ source('eodhd_raw', 'exchange_holidays') }}
    ORDER BY arrived_at DESC
    LIMIT 1
)

SELECT untyped
FROM {{ source('eodhd_raw', 'exchange_holidays') }}
WHERE (session, arrived_at) IN (SELECT session, arrived_at FROM newest) AND mapContains(untyped, 'Date')
UNION ALL
SELECT untyped
FROM {{ source('eodhd_raw', 'exchange_early_closes') }}
WHERE (session, arrived_at) IN (SELECT session, arrived_at FROM newest)
    AND (mapContains(untyped, 'Date') OR mapContains(untyped, 'EarlyClose'))
