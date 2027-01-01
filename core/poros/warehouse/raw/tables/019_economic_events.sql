-- One row for each row of each landed capture of the economic events, as `eodhd_raw.news`.
-- `references/bronze.md` describes it.
CREATE TABLE IF NOT EXISTS {eodhd_raw:Identifier}.economic_events
(
    session Date,
    arrived_at DateTime64(6, 'UTC'),
    requested_at DateTime64(6, 'UTC'),
    -- The provider's eighteen fields, under its own names. `date` is kept as written, because the
    -- provider names no time zone.
    id String,
    type Nullable(String),
    category LowCardinality(Nullable(String)),
    importance LowCardinality(Nullable(String)),
    status LowCardinality(Nullable(String)),
    country LowCardinality(Nullable(String)),
    date Nullable(String),
    period Nullable(String),
    comparison LowCardinality(Nullable(String)),
    actual Nullable(Decimal(38, 18)),
    estimate Nullable(Decimal(38, 18)),
    previous Nullable(Decimal(38, 18)),
    previous_revised_from Nullable(Decimal(38, 18)),
    change Nullable(Decimal(38, 18)),
    change_percentage Nullable(Decimal(38, 18)),
    unit LowCardinality(Nullable(String)),
    scale LowCardinality(Nullable(String)),
    updated_at Nullable(Int64),
    untyped Map(LowCardinality(String), String)
)
ENGINE = MergeTree
ORDER BY (session, arrived_at, id)
SETTINGS non_replicated_deduplication_window = 100
