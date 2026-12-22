{# 
  Pull-request scoped schemas.

  dbt's built-in behaviour appends a custom schema to the target schema, which
  means every pull request writes into the same place and two analysts testing
  at once overwrite each other. Here the target schema wins outright, so CI can
  set DBT_SCHEMA=pr_412 and that pull request's build is isolated and
  disposable. Locally the behaviour is unchanged.
#}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {%- set default_schema = target.schema -%}
    {%- if target.name == 'ci' -%}
        {{ default_schema }}
    {%- elif custom_schema_name is none -%}
        {{ default_schema }}
    {%- else -%}
        {{ default_schema }}_{{ custom_schema_name | trim }}
    {%- endif -%}
{%- endmacro %}
