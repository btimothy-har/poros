-- One row for each row of each landed capture of the earnings calendar, as `eodhd_raw.daily_prices`.
-- `references/bronze.md` describes it.
CREATE TABLE IF NOT EXISTS {eodhd_raw:Identifier}.earnings_calendar
(
    session Date,
    arrived_at DateTime64(6, 'UTC'),
    -- The provider's nine fields, under its own names. `date` is the end of the period.
    code String,
    report_date Nullable(Date),
    date Nullable(Date),
    before_after_market LowCardinality(Nullable(String)),
    currency LowCardinality(Nullable(String)),
    actual Nullable(Decimal(38, 18)),
    estimate Nullable(Decimal(38, 18)),
    difference Nullable(Decimal(38, 18)),
    percent Nullable(Decimal(38, 18)),
    untyped Map(LowCardinality(String), String)
)
ENGINE = MergeTree
ORDER BY (session, arrived_at, code)
SETTINGS non_replicated_deduplication_window = 100
