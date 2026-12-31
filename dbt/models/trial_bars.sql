-- The query of references/spine.md, as a table. Each run adds the rows that are not in it yet, also
-- those of an old capture whose code got its security later. It takes nothing away: when the spine
-- takes a code or a member back, the rows stay until a build with `--full-refresh`.
{{ config(
    materialized='incremental',
    incremental_strategy='append',
    order_by='(session, arrived_at, security_id)'
) }}

SELECT
    bar.session AS session,
    bar.arrived_at AS arrived_at,
    code.security_id AS security_id,
    bar.date AS date,
    bar.open AS open,
    bar.high AS high,
    bar.low AS low,
    bar.close AS close,
    bar.adjusted_close AS adjusted_close,
    bar.volume AS volume
FROM {{ source('warehouse', 'bronze_bars') }} AS bar
JOIN {{ source('warehouse', 'spine_code') }} AS code
    ON code.code = bar.code
    AND code.arrived_since <= bar.arrived_at AND bar.arrived_at < code.arrived_until
JOIN {{ source('warehouse', 'spine_member') }} AS member
    ON member.security_id = code.security_id AND member.universe = '{{ var("universe") }}'
    AND member.day_since <= bar.date AND bar.date < member.day_until
{% if is_incremental() %}
WHERE (bar.session, bar.arrived_at, code.security_id) NOT IN (
    SELECT session, arrived_at, security_id FROM {{ this }}
)
{% endif %}
