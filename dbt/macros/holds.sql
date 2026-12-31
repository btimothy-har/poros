{#- A test of our own: what is said of every row has to hold. Like SQL's own checks, it lets a null
    through, so whatever must not be missing needs a condition that says so. -#}
{% test holds(model, condition) %}
SELECT * FROM {{ model }} WHERE NOT ({{ condition }})
{% endtest %}
