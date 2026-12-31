-- A row is loaded even when a value cannot be typed: `untyped` names the field and what was written,
-- and the field's column holds nothing, so it has to take null. `code` is in the sorting key, which
-- cannot, so it holds an empty text then. `references/bronze.md` describes it. On a table with rows,
-- ClickHouse rewrites the changed columns once, and the statement does nothing when run again.
ALTER TABLE {eodhd_raw:Identifier}.splits
    ADD COLUMN IF NOT EXISTS untyped Map(LowCardinality(String), String),
    MODIFY COLUMN exchange LowCardinality(Nullable(String)),
    MODIFY COLUMN date Nullable(Date),
    MODIFY COLUMN split Nullable(String)
