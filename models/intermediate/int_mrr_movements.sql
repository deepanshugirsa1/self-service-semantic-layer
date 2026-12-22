-- Classifies each customer-day as exactly one movement.
--
-- The distinction that matters: a decrease that lands on zero is churn, not
-- contraction. Counting it as contraction leaves the customer in the active
-- base forever and is the most common way a revenue waterfall stops tying.
--
-- "new" versus "reactivation" is decided by whether the customer has ever been
-- active before this day, not by a dormancy window.

with daily as (
    select * from {{ ref('int_customer_daily') }}
),

lagged as (
    select
        *,
        lag(mrr) over w       as prev_mrr,
        lag(is_active) over w as prev_is_active,
        coalesce(
            max(case when is_active then 1 else 0 end) over (
                partition by customer_id
                order by date_day
                rows between unbounded preceding and 1 preceding
            ),
            0
        ) as was_ever_active
    from daily
    window w as (partition by customer_id order by date_day)
)

select
    date_day,
    date_trunc('month', date_day) as date_month,
    customer_id,
    is_internal,
    plan,
    mrr,
    coalesce(prev_mrr, 0) as prev_mrr,
    case
        when is_active and not coalesce(prev_is_active, false) and was_ever_active = 0
            then 'new'
        when is_active and not coalesce(prev_is_active, false) and was_ever_active = 1
            then 'reactivation'
        when not is_active and coalesce(prev_is_active, false)
            then 'churn'
        when is_active and coalesce(prev_is_active, false) and mrr > prev_mrr
            then 'expansion'
        when is_active and coalesce(prev_is_active, false) and mrr < prev_mrr
            then 'contraction'
        else 'none'
    end as movement,
    mrr - coalesce(prev_mrr, 0) as mrr_delta
from lagged
