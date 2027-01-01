{#- The days on which the calendar and our own bars of SPY disagree, among the days from the first
    session that was captured to the last: a session without a price of SPY, or a price of SPY on a
    day that is no session. `recent` takes the last 30 of those days, and the other one all before. -#}
{% macro calendar_against_spy(recent) %}
{%- set disagreements %}
WITH loaded AS (
    SELECT min(session) AS first_day, max(session) AS last_day
    FROM {{ source('eodhd_raw', 'daily_prices') }}
),

priced AS (
    SELECT DISTINCT date AS day FROM {{ source('eodhd_raw', 'daily_prices') }} WHERE code = 'SPY'
)

SELECT
    calendar.date AS day,
    if(calendar.is_session, 'a session without a price of SPY', 'a price of SPY on no session') AS what
FROM {{ ref('trading_days') }} AS calendar
CROSS JOIN loaded
WHERE calendar.date >= loaded.first_day AND calendar.date <= loaded.last_day
    AND calendar.date {{ '>' if recent else '<=' }} loaded.last_day - 30
    AND calendar.is_session != (calendar.date IN (SELECT day FROM priced))
ORDER BY day
{%- endset %}
{#- dbt only counts the rows of a failed check, so the days are printed from here. #}
{%- if execute %}
    {%- for row in run_query(disagreements) %}
        {{- print(row['day'] ~ ': ' ~ row['what']) }}
    {%- endfor %}
{%- endif %}
{{ disagreements }}
{% endmacro %}
