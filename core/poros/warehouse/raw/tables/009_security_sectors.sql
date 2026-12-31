-- The sector of a security between two market dates. `references/spine.md` describes it.
CREATE TABLE IF NOT EXISTS {reference:Identifier}.security_sectors
(
    security_id Int64,
    sector String,
    -- To compare with a row's `date`.
    day_since Date32,
    day_until Date32
)
ENGINE = MergeTree
ORDER BY (security_id, day_since)
SETTINGS non_replicated_deduplication_window = 100
