-- A gap in the newest days: somebody can still look, so the build fails. An older one is only counted.
{%- set gaps %}
SELECT security_id, date
FROM {{ ref('price_gaps') }}
WHERE days_ago < 7
ORDER BY date, security_id
{%- endset %}
{#- dbt only counts the rows of a failed check, so they are printed from here. #}
{%- if execute %}
    {%- for row in run_query(gaps) %}
        {{- print(row['date'] ~ ': security ' ~ row['security_id'] ~ ' has no price') }}
    {%- endfor %}
{%- endif %}
{{ gaps }}
