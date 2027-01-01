-- One row for each calendar day from the first session of 2005, as the newest capture of the
-- exchange details has the calendar. Where the capture has nothing of a day's year, whether it is a
-- session is not known, and is null.
{{ config(materialized='table', order_by='date') }}

{#- A real year has eight weekday holidays or more. With fewer, the year is not in the capture. #}
{%- set fewest_holidays = 7 %}
{%- set regular_close = '16:00' %}
{#- An early close as it can be read: a time from 10:00 to 15:59, with or without its seconds. #}
{%- set readable = '^1[0-5]:[0-5][0-9](:00)?$' %}

-- One answer holds the holidays and the early closes, so the newest that has holidays is taken for both.
WITH newest AS (
    SELECT session, arrived_at
    FROM {{ source('eodhd_raw', 'exchange_holidays') }}
    ORDER BY arrived_at DESC
    LIMIT 1
),

-- A row on a weekend closes nothing. The provider has a second row for the day observed.
holidays AS (
    SELECT assumeNotNull(Date) AS day, min(ifNull(Holiday, '')) AS name
    FROM {{ source('eodhd_raw', 'exchange_holidays') }}
    WHERE (session, arrived_at) IN (SELECT session, arrived_at FROM newest)
        AND Date IS NOT NULL AND toDayOfWeek(assumeNotNull(Date)) <= 5
    GROUP BY day
),

covered AS (
    SELECT toYear(day) AS year
    FROM holidays
    GROUP BY year
    HAVING count() >= {{ fewest_holidays }}
),

early AS (
    SELECT assumeNotNull(Date) AS day, min(ifNull(EarlyClose, '')) AS written
    FROM {{ source('eodhd_raw', 'exchange_early_closes') }}
    WHERE (session, arrived_at) IN (SELECT session, arrived_at FROM newest) AND Date IS NOT NULL
    GROUP BY day
),

-- From the first session of 2005 to the end of the last year that the capture has.
days AS (
    SELECT arrayJoin(arrayMap(
        number -> toDate('2005-01-03') + number,
        range(toUInt32(toDate(concat(toString(max(year)), '-12-31')) - toDate('2005-01-03') + 1))
    )) AS day
    FROM covered
    HAVING count() > 0
),

calendar AS (
    SELECT
        days.day AS day,
        -- A join that finds nothing gives 0 and an empty text, not null.
        days.day IN (SELECT day FROM holidays) AS is_holiday,
        toYear(days.day) IN (SELECT year FROM covered) AS is_covered,
        toYear(days.day) IN (SELECT toYear(day) FROM early) AS has_early_closes,
        days.day IN (SELECT day FROM early) AS is_early,
        holidays.name AS name,
        early.written AS written
    FROM days
    LEFT JOIN holidays ON holidays.day = days.day
    LEFT JOIN early ON early.day = days.day
),

sessions AS (
    SELECT
        *,
        if(is_covered, toDayOfWeek(day) <= 5 AND NOT is_holiday, NULL) AS open_day
    FROM calendar
)

SELECT
    day AS date,
    CAST(open_day, 'Nullable(Bool)') AS is_session,
    if(is_covered AND is_holiday, name, '') AS holiday,
    CAST(ifNull(open_day, 0) AND is_early, 'Bool') AS early_close,
    CAST(if(ifNull(open_day, 0), has_early_closes, NULL), 'Nullable(Bool)') AS close_known,
    toTimeZone(
        toDateTime(
            if(
                ifNull(open_day, 0),
                multiIf(
                    NOT is_early, concat(toString(day), ' {{ regular_close }}:00'),
                    match(written, '{{ readable }}'), concat(toString(day), ' ', substring(written, 1, 5), ':00'),
                    NULL
                ),
                NULL
            ),
            'America/New_York'
        ),
        'UTC'
    ) AS closes_at,
    (SELECT arrived_at FROM newest) AS calendar_arrived_at
FROM sessions
