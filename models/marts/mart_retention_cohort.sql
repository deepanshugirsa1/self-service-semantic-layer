-- Serves: logo_retention_d30
--
-- A cohort that signed up fewer than thirty days before the end of the data has
-- not had the chance to retain. It is excluded, not reported as low. Leaving
-- immature cohorts in is what makes the right-hand edge of every retention
-- chart fall off a cliff.

with bounds as (
    select max(date_day) as max_date from {{ ref('int_customer_daily') }}
),

cohort as (
    select
        customers.signup_month,
        customers.customer_id,
        customers.signup_date
    from {{ ref('stg_customers') }} as customers
    cross join bounds
    where not customers.is_internal
      and customers.signup_date + interval 30 day <= bounds.max_date
),

retained as (
    select
        cohort.signup_month,
        cohort.customer_id,
        max(case when daily.is_active then 1 else 0 end) as is_retained_d30
    from cohort
    left join {{ ref('int_customer_daily') }} as daily
        on daily.customer_id = cohort.customer_id
       and daily.date_day = cohort.signup_date + interval 30 day
    group by cohort.signup_month, cohort.customer_id
)

select
    signup_month                                      as cohort_month,
    count(distinct customer_id)                       as cohort_customers,
    sum(is_retained_d30)                              as retained_customers,
    sum(is_retained_d30) / nullif(count(distinct customer_id), 0) as logo_retention_d30
from retained
group by signup_month
