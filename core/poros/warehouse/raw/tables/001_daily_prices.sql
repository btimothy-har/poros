-- One row for each row of each landed capture of daily prices. `references/bronze.md` describes it.
CREATE TABLE IF NOT EXISTS {eodhd_raw:Identifier}.daily_prices
(
    -- The capture: the session that was asked for, and when the answer arrived.
    session Date,
    arrived_at DateTime64(6, 'UTC'),
    -- The provider's nine fields, under its own names.
    code String,
    exchange_short_name LowCardinality(String),
    date Date,
    open Nullable(Decimal(38, 18)),
    high Nullable(Decimal(38, 18)),
    low Nullable(Decimal(38, 18)),
    close Nullable(Decimal(38, 18)),
    adjusted_close Nullable(Decimal(38, 18)),
    volume Nullable(Decimal(38, 18))
)
ENGINE = MergeTree
ORDER BY (session, arrived_at, code)
