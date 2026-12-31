-- The query of references/spine.md, and of each security's day only the newest capture. The table is
-- built whole on every run, so it says what bronze and the register say today.
{{ config(materialized='table', order_by='(security_id, date)') }}

SELECT
    code.security_id AS security_id,
    price.date AS date,
    price.open AS open,
    price.high AS high,
    price.low AS low,
    price.close AS close,
    price.volume AS volume,
    price.adjusted_close AS adjusted_close,
    price.arrived_at AS arrived_at
FROM {{ source('eodhd_raw', 'daily_prices') }} AS price
JOIN {{ source('reference', 'security_codes') }} AS code
    ON code.code = price.code
    AND code.arrived_since <= price.arrived_at AND price.arrived_at < code.arrived_until
JOIN {{ source('reference', 'universe_members') }} AS member
    ON member.security_id = code.security_id AND member.universe IN ('{{ var("universes") | join("', '") }}')
    AND member.day_since <= price.date AND price.date < member.day_until
-- The join to the members gives a row once for each universe that the security is in on the day, and
-- one of them is kept. Two rows of one capture both stay, so that the check for a double row sees them.
QUALIFY price.arrived_at = max(price.arrived_at) OVER (PARTITION BY code.security_id, price.date)
    AND member.universe = min(member.universe) OVER (PARTITION BY code.security_id, price.date)
