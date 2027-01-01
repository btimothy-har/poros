-- One row for each row of each landed capture of symbol changes, as `eodhd_raw.daily_prices`.
-- `references/bronze.md` describes it.
CREATE TABLE IF NOT EXISTS {eodhd_raw:Identifier}.symbol_changes
(
    session Date,
    arrived_at DateTime64(6, 'UTC'),
    -- The provider's five fields, under its own names.
    old_symbol String,
    new_symbol String,
    company_name Nullable(String),
    effective Nullable(Date),
    exchange LowCardinality(Nullable(String)),
    untyped Map(LowCardinality(String), String)
)
ENGINE = MergeTree
ORDER BY (session, arrived_at, old_symbol)
SETTINGS non_replicated_deduplication_window = 100
