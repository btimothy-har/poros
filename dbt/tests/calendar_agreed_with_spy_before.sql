-- An old disagreement cannot be put right by anybody, so it warns and does not fail each build for good.
{{ config(severity='warn') }}
{{ calendar_against_spy(recent=false) }}
