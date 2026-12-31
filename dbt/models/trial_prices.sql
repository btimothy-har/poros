-- The query of references/spine.md, as a table. Each run adds the rows that are not in it yet, also
-- those of an old capture whose code got its security later. It takes nothing away: when the copy
-- takes a code or a member back, the rows stay until a build with `--full-refresh`.
{{ config(
    materialized='incremental',
    incremental_strategy='append',
    order_by='(session, arrived_at, security_id)'
) }}

SELECT
    price.session AS session,
    price.arrived_at AS arrived_at,
    code.security_id AS security_id,
    price.date AS date,
    price.open AS open,
    price.high AS high,
    price.low AS low,
    price.close AS close,
    price.adjusted_close AS adjusted_close,
    price.volume AS volume
FROM {{ source('bronze', 'daily_prices') }} AS price
JOIN {{ source('reference', 'security_codes') }} AS code
    ON code.code = price.code
    AND code.arrived_since <= price.arrived_at AND price.arrived_at < code.arrived_until
JOIN {{ source('reference', 'universe_members') }} AS member
    ON member.security_id = code.security_id AND member.universe = '{{ var("universe") }}'
    AND member.day_since <= price.date AND price.date < member.day_until
{% if is_incremental() %}
WHERE (price.session, price.arrived_at, code.security_id) NOT IN (
    SELECT session, arrived_at, security_id FROM {{ this }}
)
{% endif %}
