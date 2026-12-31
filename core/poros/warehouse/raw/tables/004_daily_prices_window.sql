-- An insert that arrives a second time, among the last 100, adds nothing. `references/bronze.md`
-- says why. It changes a setting and rewrites no row.
ALTER TABLE {eodhd_raw:Identifier}.daily_prices MODIFY SETTING non_replicated_deduplication_window = 100
