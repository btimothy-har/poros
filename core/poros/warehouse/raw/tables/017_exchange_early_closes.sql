-- One row for each early close of each landed capture of the exchange details, as
-- `eodhd_raw.daily_prices`. `references/bronze.md` describes it.
CREATE TABLE IF NOT EXISTS {eodhd_raw:Identifier}.exchange_early_closes
(
    session Date,
    arrived_at DateTime64(6, 'UTC'),
    -- The provider's fields, under its own names.
    Date Nullable(Date),
    Holiday Nullable(String),
    Type LowCardinality(Nullable(String)),
    EarlyClose Nullable(String),
    untyped Map(LowCardinality(String), String)
)
ENGINE = MergeTree
ORDER BY (session, arrived_at)
SETTINGS non_replicated_deduplication_window = 100
