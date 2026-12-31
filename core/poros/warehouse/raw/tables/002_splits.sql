-- One row for each row of each landed capture of splits. `references/bronze.md` describes it.
CREATE TABLE IF NOT EXISTS {eodhd_raw:Identifier}.splits
(
    -- The capture: the session that was asked for, and when the answer arrived.
    session Date,
    arrived_at DateTime64(6, 'UTC'),
    -- The provider's four fields, under its own names.
    code String,
    exchange LowCardinality(String),
    date Date,
    split String
)
ENGINE = MergeTree
ORDER BY (session, arrived_at, code)
