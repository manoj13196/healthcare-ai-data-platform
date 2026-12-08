with bounds as (
    select min(month_start) as first_day, max(month_start) as last_day
    from {{ ref('fact_encounters') }}
)
select
    date_value::date as date_day,
    extract(year from date_value)::integer as year,
    extract(month from date_value)::integer as month,
    to_char(date_value, 'YYYY-MM') as year_month,
    extract(quarter from date_value)::integer as quarter
from bounds
cross join lateral generate_series(first_day, last_day, interval '1 day') as date_value
