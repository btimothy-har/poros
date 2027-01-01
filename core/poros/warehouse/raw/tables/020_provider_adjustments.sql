-- From which moment on the provider's adjusted close of a security held the split or dividend of a
-- day, as `poros adjusted` found it out. It is asked about the days before old prices were fetched: the
-- provider had applied some of their events and not others. `references/spine.md` describes it.
CREATE TABLE IF NOT EXISTS {reference:Identifier}.provider_adjustments
(
    security_id Int64,
    ex_day Date,
    -- To compare with a price's `arrived_at`: one that arrived earlier does not hold the event.
    held_since DateTime64(6, 'UTC'),
    -- Of two answers about one event the newer counts.
    settled_at DateTime64(6, 'UTC')
)
ENGINE = MergeTree
ORDER BY (security_id, ex_day, settled_at)
SETTINGS non_replicated_deduplication_window = 100
