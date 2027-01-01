-- One row for each admitted security, as it is today. It is no record of an earlier day.
{{ config(materialized='table', order_by='security_id') }}

-- The list is the newest of the day that the register knows, in New York, or before, as an admission
-- pairs them. A newer list beside an older register could name another company under a code.
WITH newest AS (
    SELECT session, arrived_at
    FROM {{ source('eodhd_raw', 'symbols') }}
    WHERE session <= (
        SELECT toDate(max(register_known_at), 'America/New_York')
        FROM {{ source('reference', 'securities') }}
    )
    ORDER BY arrived_at DESC
    LIMIT 1
),

-- A code can be in the list more than once. One row of it is taken.
listing AS (
    SELECT
        Code AS code,
        arrived_at,
        ifNull(Name, '') AS name,
        ifNull(Type, '') AS type,
        ifNull(Exchange, '') AS exchange
    FROM {{ source('eodhd_raw', 'symbols') }}
    WHERE (session, arrived_at) IN (SELECT session, arrived_at FROM newest) AND Code != ''
    ORDER BY code, exchange, type, name
    LIMIT 1 BY code
),

members AS (
    SELECT security_id, arraySort(groupArray(universe)) AS universes
    FROM {{ source('reference', 'universe_members') }}
    WHERE day_since <= toDate(now(), 'America/New_York') AND toDate(now(), 'America/New_York') < day_until
    GROUP BY security_id
)

SELECT
    security.security_id AS security_id,
    security.code AS code,
    security.code_in_doubt AS code_in_doubt,
    -- A join that finds nothing gives an empty text, not null.
    CAST(listing.code != '', 'Bool') AS listed,
    -- While the code is in doubt, what the list has under it may be another company's.
    if(security.code_in_doubt, '', listing.name) AS name,
    if(security.code_in_doubt, '', listing.type) AS type,
    if(security.code_in_doubt, '', listing.exchange) AS exchange,
    members.universes AS universes,
    (SELECT arrived_at FROM newest) AS list_arrived_at,
    security.register_known_at AS register_known_at
FROM {{ source('reference', 'securities') }} AS security
LEFT JOIN listing ON listing.code = security.code
LEFT JOIN members ON members.security_id = security.security_id
