-- Which security a code surely is, for a row that arrived between two moments. `references/spine.md`
-- describes it. The window drops an insert that arrives twice, as in the bronze tables.
CREATE TABLE IF NOT EXISTS {reference:Identifier}.security_codes
(
    code String,
    security_id Int64,
    -- To compare with a row's `arrived_at`, and never with its date.
    arrived_since DateTime64(6, 'UTC'),
    arrived_until DateTime64(6, 'UTC')
)
ENGINE = MergeTree
ORDER BY (code, arrived_since)
SETTINGS non_replicated_deduplication_window = 100
