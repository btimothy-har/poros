-- One row for each row of each landed capture of dividends. `references/bronze.md` describes it.
CREATE TABLE IF NOT EXISTS {eodhd_raw:Identifier}.dividends
(
    -- The capture: the session that was asked for, and when the answer arrived.
    session Date,
    arrived_at DateTime64(6, 'UTC'),
    -- The provider's ten fields, under its own names.
    code String,
    exchange LowCardinality(String),
    date Date,
    dividend Decimal(38, 18),
    currency LowCardinality(String),
    unadjustedValue Decimal(38, 18),
    declarationDate Nullable(Date),
    recordDate Nullable(Date),
    paymentDate Nullable(Date),
    period LowCardinality(Nullable(String))
)
ENGINE = MergeTree
ORDER BY (session, arrived_at, code)
