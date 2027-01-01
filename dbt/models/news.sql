-- One row for each article that can be placed in time, with our IDs for the companies that it names.
-- An article is its link, and the first capture that held it wins, so a row says what was had at
-- `first_captured_at`.
--
-- The IDs are made from narrow columns, and the long texts are joined on last. The narrow rows are
-- the side of that join that is held in memory, and the year of texts streams past them.
{{ config(
    materialized='table',
    order_by='(published_at, article_id)',
    settings={'default_compression_codec': "'ZSTD(3)'"},
) }}

{%- set article %}sipHash64(if(ifNull(link, '') = '', concat(toString(assumeNotNull(date)), ifNull(title, ''), ifNull(content, '')), ifNull(link, ''))){% endset %}
{#- Which capture, and of two rows of one capture with one link, which of them. #}
{%- set version %}(arrived_at, session, sipHash64(toString(date), ifNull(title, ''), ifNull(content, ''), toString(symbols))){% endset %}

WITH first AS (
    SELECT
        {{ article }} AS article_id,
        min({{ version }}) AS version,
        argMin(assumeNotNull(date), {{ version }}) AS published,
        -- Not named `symbols`, or the version above would read this in place of the column.
        argMin(symbols, {{ version }}) AS named_symbols
    FROM {{ source('eodhd_raw', 'news') }}
    -- A row whose moment could not be typed cannot be placed in time, and is left out.
    WHERE date IS NOT NULL
    GROUP BY article_id
),

-- The codes that each article names, without the provider's ending. Only US ones can be ours.
named AS (
    SELECT
        article_id,
        published,
        arrayJoin(arrayDistinct(arrayMap(
            symbol -> substring(symbol, 1, length(symbol) - 3),
            arrayFilter(symbol -> endsWith(symbol, '.US'), named_symbols)
        ))) AS code
    FROM first
),

-- The first security that the register knows under each code, and from when it knows the code.
holder AS (
    SELECT
        code,
        argMin(security_id, arrived_since) AS security_id,
        min(arrived_since) AS known_since
    FROM {{ source('reference', 'security_codes') }}
    GROUP BY code
),

-- Older than that, and so tied by what the register did not see. The guards need to know these.
older AS (
    SELECT
        named.article_id AS article_id,
        named.code AS code,
        holder.security_id AS security_id,
        toDate(named.published, 'America/New_York') AS day
    FROM named
    JOIN holder ON holder.code = named.code
    WHERE named.published < holder.known_since
),

-- The day of each security's first bar under its code, which the provider fetched as the register
-- had the code: references/spine.md.
first_bar AS (
    SELECT code.code AS code, code.security_id AS security_id, min(price.date) AS day
    FROM {{ source('eodhd_raw', 'daily_prices') }} AS price
    JOIN {{ source('reference', 'security_codes') }} AS code
        ON code.code = price.code
        AND code.arrived_since <= price.arrived_at AND price.arrived_at < code.arrived_until
    WHERE price.code IN (SELECT code FROM older)
    GROUP BY code.code, code.security_id
),

-- Every code that a landed symbol change names, as the old one or the new one.
changed AS (
    SELECT replaceRegexpOne(arrayJoin([old_symbol, new_symbol]), '[.]US$', '') AS code
    FROM {{ source('eodhd_raw', 'symbol_changes') }}
),

-- Every matched pair of an article and a security.
ties AS (
    -- The code at the article's own moment.
    SELECT named.article_id AS article_id, code.security_id AS security_id
    FROM named
    JOIN {{ source('reference', 'security_codes') }} AS code
        ON code.code = named.code
        AND code.arrived_since <= named.published AND named.published < code.arrived_until

    UNION ALL

    -- Before the register knew the code: its first holder, if that security had a bar under it by
    -- then and no symbol change names it. With no symbol change at all there is no guard.
    SELECT older.article_id, older.security_id
    FROM older
    JOIN first_bar ON first_bar.code = older.code AND first_bar.security_id = older.security_id
    WHERE first_bar.day <= older.day
        AND older.code NOT IN (SELECT code FROM changed)
        AND (SELECT count() FROM changed) > 0
),

-- One narrow row for each article: which capture's text it takes, and its IDs, of which there may
-- be none. Two codes of an article can mean one security, which is there once.
articles AS (
    SELECT first.article_id AS article_id, first.version AS version, ids.security_ids AS security_ids
    FROM first
    LEFT JOIN (
        SELECT article_id, arraySort(groupUniqArray(security_id)) AS security_ids
        FROM ties
        GROUP BY article_id
    ) AS ids ON ids.article_id = first.article_id
),

-- The rows of bronze, with which article and capture each is.
texts AS (
    SELECT
        {{ article }} AS article_id,
        {{ version }} AS version,
        assumeNotNull(date) AS published_at,
        arrived_at,
        title,
        content,
        link,
        symbols,
        tags,
        sentiment
    FROM {{ source('eodhd_raw', 'news') }}
    WHERE date IS NOT NULL
)

SELECT
    articles.article_id AS article_id,
    texts.published_at AS published_at,
    texts.arrived_at AS first_captured_at,
    texts.title AS title,
    texts.content AS content,
    texts.link AS link,
    texts.symbols AS symbols,
    articles.security_ids AS security_ids,
    texts.tags AS tags,
    {%- for score in ['polarity', 'neg', 'neu', 'pos'] %}
    if(mapContains(texts.sentiment, '{{ score }}'), texts.sentiment['{{ score }}'], NULL) AS sentiment_{{ score }}{{ ',' if not loop.last }}
    {%- endfor %}
FROM texts
JOIN articles ON articles.article_id = texts.article_id AND articles.version = texts.version
-- Two rows of one capture that say the same are one.
LIMIT 1 BY articles.article_id
-- Left to itself ClickHouse may hold the texts and not the narrow rows. The smaller blocks and the
-- few threads keep the texts that are in memory at once to a little.
SETTINGS query_plan_join_swap_table = 'false', query_plan_optimize_join_order_limit = 0,
    max_threads = 4, max_block_size = 8192, min_insert_block_size_bytes = 67108864
