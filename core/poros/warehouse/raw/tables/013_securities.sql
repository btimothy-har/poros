-- One row for each admitted security, as the register has it at the moment of the copy.
-- `references/spine.md` describes it.
CREATE TABLE IF NOT EXISTS {reference:Identifier}.securities
(
    security_id Int64,
    -- The code it holds, also while that code is in doubt, and an empty text when it holds none.
    code String,
    code_in_doubt Bool,
    -- The newest moment of capture that the register knows.
    register_known_at Nullable(DateTime64(6, 'UTC'))
)
ENGINE = MergeTree
ORDER BY security_id
SETTINGS non_replicated_deduplication_window = 100
