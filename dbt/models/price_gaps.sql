-- One row for each security of `daily_prices` and session on which it has no row, although it had
-- one before, and has one later or is still a member. A day of which the calendar does not say
-- whether it was a session has its row too, with a null `is_session`, so that it is not taken for none.
{{ config(materialized='table', order_by='(security_id, date)') }}

WITH prices AS (
    SELECT security_id, date FROM {{ ref('daily_prices') }}
),

-- The newest day with prices that is not known to be closed. The capture asks on holidays too.
newest AS (
    SELECT max(date) AS day
    FROM prices
    WHERE date NOT IN (SELECT date FROM {{ ref('trading_days') }} WHERE NOT is_session)
),

members AS (
    SELECT security_id, day_since, day_until
    FROM {{ source('reference', 'universe_members') }}
    WHERE universe IN ('{{ var("universes") | join("', '") }}')
),

spans AS (
    SELECT security_id, min(date) AS first_day, max(date) AS last_row
    FROM prices
    GROUP BY security_id
),

days AS (
    SELECT
        security_id,
        arrayJoin(arrayMap(
            number -> first_day + number,
            range(toUInt32(
                -- A security that is still a member should have a row up to the newest day.
                if(
                    security_id IN (
                        SELECT security_id FROM members
                        WHERE day_since <= (SELECT day FROM newest)
                            AND (SELECT day FROM newest) < day_until
                    ),
                    (SELECT day FROM newest), last_row
                )
                - first_day + 1
            ))
        )) AS day
    FROM spans
),

-- Not the days between its leaving a universe and its coming back.
member_days AS (
    SELECT DISTINCT days.security_id AS security_id, days.day AS day
    FROM days
    JOIN members ON members.security_id = days.security_id
    WHERE members.day_since <= days.day AND days.day < members.day_until
)

SELECT
    gap.security_id AS security_id,
    gap.day AS date,
    -- From the newest day with prices. The check reads this table alone, so that dbt does not run it
    -- with the prices' build.
    toUInt32(greatest(0, (SELECT day FROM newest) - gap.day)) AS days_ago,
    -- True for a gap. Null where the calendar has nothing of the day: a join that finds nothing
    -- gives null too.
    calendar.is_session AS is_session
FROM member_days AS gap
LEFT JOIN {{ ref('trading_days') }} AS calendar ON calendar.date = gap.day
WHERE (gap.security_id, gap.day) NOT IN (SELECT security_id, date FROM prices)
    AND toDayOfWeek(gap.day) <= 5
    AND ifNull(calendar.is_session, true)
