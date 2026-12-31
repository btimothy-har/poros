-- As 010 for splits. `references/bronze.md` describes it.
ALTER TABLE {eodhd_raw:Identifier}.dividends
    ADD COLUMN IF NOT EXISTS untyped Map(LowCardinality(String), String),
    MODIFY COLUMN exchange LowCardinality(Nullable(String)),
    MODIFY COLUMN date Nullable(Date),
    MODIFY COLUMN dividend Nullable(Decimal(38, 18)),
    MODIFY COLUMN currency LowCardinality(Nullable(String)),
    MODIFY COLUMN unadjustedValue Nullable(Decimal(38, 18))
