-- One row for each row of each landed symbol list, as `eodhd_raw.daily_prices`.
-- `references/bronze.md` describes it. `Code` is in the sorting key, which cannot take null, so it
-- holds an empty text where none could be typed.
CREATE TABLE IF NOT EXISTS {eodhd_raw:Identifier}.symbols
(
    session Date,
    arrived_at DateTime64(6, 'UTC'),
    -- The provider's seven fields, under its own names.
    Code String,
    Name Nullable(String),
    Country LowCardinality(Nullable(String)),
    Exchange LowCardinality(Nullable(String)),
    Currency LowCardinality(Nullable(String)),
    Type LowCardinality(Nullable(String)),
    Isin Nullable(String),
    untyped Map(LowCardinality(String), String)
)
ENGINE = MergeTree
ORDER BY (session, arrived_at, Code)
SETTINGS non_replicated_deduplication_window = 100
