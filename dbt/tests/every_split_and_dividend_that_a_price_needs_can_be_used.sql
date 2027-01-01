-- One that cannot be used makes every price before it 0, so those of such a security are looked at. Only
-- what cannot be read is found here. A dividend as large as the price fails the check above zero alone.
{%- set unusable %}
SELECT security_id, ex_day, written
FROM ({{ price_events() }})
WHERE NOT usable AND security_id IN (
    SELECT security_id FROM {{ ref('daily_prices') }} WHERE adjusted_close = 0
)
ORDER BY security_id, ex_day
{%- endset %}
{#- dbt only counts the rows of a failed check, so the events are printed from here. #}
{%- if execute %}
    {%- for row in run_query(unusable) %}
        {{- print('security ' ~ row['security_id'] ~ ' on ' ~ row['ex_day'] ~ ': ' ~ row['written']) }}
    {%- endfor %}
{%- endif %}
{{ unusable }}
