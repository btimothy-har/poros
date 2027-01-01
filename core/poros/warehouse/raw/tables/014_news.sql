-- One row for each article of each landed capture of news, as `eodhd_raw.daily_prices`.
-- `references/bronze.md` describes it. `requested_at` tells today so far from a whole day. The long
-- texts are compressed harder than ClickHouse does by itself, because the server's disk is small.
CREATE TABLE IF NOT EXISTS {eodhd_raw:Identifier}.news
(
    session Date,
    arrived_at DateTime64(6, 'UTC'),
    requested_at DateTime64(6, 'UTC'),
    -- The provider's seven fields, under its own names.
    date Nullable(DateTime64(6, 'UTC')),
    title Nullable(String) CODEC(ZSTD(3)),
    content Nullable(String) CODEC(ZSTD(3)),
    link Nullable(String) CODEC(ZSTD(3)),
    symbols Array(String),
    tags Array(String) CODEC(ZSTD(3)),
    sentiment Map(LowCardinality(String), Decimal(38, 18)) CODEC(ZSTD(3)),
    untyped Map(LowCardinality(String), String)
)
ENGINE = MergeTree
ORDER BY (session, arrived_at)
SETTINGS non_replicated_deduplication_window = 100
