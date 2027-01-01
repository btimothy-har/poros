-- One row for each release of the economic events, by the provider's `id`, as the newest capture
-- that held it has it. Every release is kept, whatever its name or importance. It says what is
-- known now, and no replay may read it: bronze keeps every capture.
{{ config(
    materialized='table',
    order_by='(release_at, release_id)',
    settings={'allow_nullable_key': 1},
) }}

{#- The provider writes a day and a time without a time zone. This is the one place that says which
    it is, and references/silver.md says how to see whether that holds. #}
{%- set provider_zone = 'UTC' %}

WITH
-- One row for each capture that had the release. Two pages of a capture can hold it twice, and the
-- one that the provider updated last is taken.
held AS (
    SELECT
        id AS release_id,
        arrived_at,
        type,
        category,
        importance,
        period,
        comparison,
        date,
        estimate,
        previous,
        previous_revised_from,
        actual,
        unit,
        scale
    FROM {{ source('eodhd_raw', 'economic_events') }}
    WHERE id != ''
    ORDER BY
        release_id, arrived_at, updated_at DESC, actual IS NULL,
        toString(tuple(type, category, importance, period, comparison, date, estimate, previous, actual))
    LIMIT 1 BY release_id, arrived_at
),

latest AS (
    SELECT
        *,
        -- In a tuple, or argMax would pass over a null and take an older capture's value.
        argMax(tuple(actual), arrived_at) OVER (PARTITION BY release_id) AS present
    FROM held
),

-- The last capture that had no actual, and the last that did not have the present one. Each is 1970
-- when there was none.
changed AS (
    SELECT
        *,
        maxIf(arrived_at, actual IS NULL) OVER (PARTITION BY release_id) AS without_actual_at,
        maxIf(arrived_at, actual IS NULL OR actual != present.1)
            OVER (PARTITION BY release_id) AS other_actual_at
    FROM latest
),

releases AS (
    SELECT
        release_id,
        argMax(
            tuple(
                type, category, importance, period, comparison, date, estimate, previous,
                previous_revised_from, actual, unit, scale
            ),
            arrived_at
        ) AS newest,
        min(arrived_at) AS first_captured_at,
        minIf(arrived_at, arrived_at > without_actual_at) AS with_actual_at,
        minIf(arrived_at, arrived_at > other_actual_at) AS present_actual_at,
        max(arrived_at) AS last_captured_at
    FROM changed
    GROUP BY release_id
)

SELECT
    release_id AS release_id,
    newest.1 AS name,
    newest.2 AS category,
    newest.3 AS importance,
    newest.4 AS period,
    newest.5 AS comparison,
    toTimeZone(parseDateTime64BestEffortOrNull(newest.6, 6, '{{ provider_zone }}'), 'UTC') AS release_at,
    newest.7 AS estimate,
    newest.8 AS previous,
    newest.9 AS previous_revised_from,
    newest.10 AS actual,
    newest.11 AS unit,
    newest.12 AS scale,
    first_captured_at AS first_captured_at,
    if(newest.10 IS NULL, NULL, with_actual_at) AS has_actual_since,
    if(newest.10 IS NULL, NULL, present_actual_at) AS actual_since,
    last_captured_at AS last_captured_at
FROM releases
