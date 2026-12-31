-- Who is in a universe between two market dates. `references/spine.md` describes it.
CREATE TABLE IF NOT EXISTS {reference:Identifier}.universe_members
(
    universe String,
    security_id Int64,
    -- To compare with a row's `date`. Date32, because Date starts in 1970 and some members do not.
    day_since Date32,
    day_until Date32
)
ENGINE = MergeTree
ORDER BY (universe, security_id, day_since)
SETTINGS non_replicated_deduplication_window = 100
