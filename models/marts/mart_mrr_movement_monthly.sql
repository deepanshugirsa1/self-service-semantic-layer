-- Serves: new_mrr, expansion_mrr, contraction_mrr, churned_mrr,
--         reactivation_mrr, gross_mrr_churn_rate, net_revenue_retention
--
-- Opening MRR is the previous month's closing balance, not the balance on the
-- first day of this month. The first day already contains that day's movements,
-- so using it counts them twice and the waterfall stops tying. The singular
-- test assert_movements_tie_to_mrr_change.sql holds this honest.
--
-- Net revenue retention is computed on the opening cohort only: opening plus
-- expansion plus contraction plus churn, over opening. New customers acquired
-- during the month are excluded by construction, because including them gives a
-- number that can never fall below 100 percent and therefore says nothing.

with daily_totals as (
    select
        date_day,
        date_trunc('month', date_day) as date_month,
        sum(mrr) as total_mrr
    from {{ ref('int_customer_daily') }}
    where is_active
      and not is_internal
    group by date_day
),

month_close as (
    select
        date_month,
        max(date_day) as last_day
    from daily_totals
    group by date_month
),

balances as (
    select
        month_close.date_month,
        daily_totals.total_mrr as closing_mrr,
        coalesce(
            lag(daily_totals.total_mrr) over (order by month_close.date_month),
            0
        ) as opening_mrr
    from month_close
    inner join daily_totals
        on daily_totals.date_day = month_close.last_day
),

movements as (
    select
        date_month,
        sum(case when movement = 'new'          then mrr_delta else 0 end) as new_mrr,
        sum(case when movement = 'expansion'    then mrr_delta else 0 end) as expansion_mrr,
        sum(case when movement = 'contraction'  then mrr_delta else 0 end) as contraction_mrr,
        sum(case when movement = 'churn'        then mrr_delta else 0 end) as churned_mrr,
        sum(case when movement = 'reactivation' then mrr_delta else 0 end) as reactivation_mrr
    from {{ ref('int_mrr_movements') }}
    where not is_internal
    group by date_month
)

select
    balances.date_month,
    balances.opening_mrr,
    movements.new_mrr,
    movements.expansion_mrr,
    movements.contraction_mrr,
    movements.churned_mrr,
    movements.reactivation_mrr,
    balances.closing_mrr,
    abs(movements.churned_mrr) / nullif(balances.opening_mrr, 0) as gross_mrr_churn_rate,
    (balances.opening_mrr
        + movements.expansion_mrr
        + movements.contraction_mrr
        + movements.churned_mrr) / nullif(balances.opening_mrr, 0) as net_revenue_retention
from balances
inner join movements
    on movements.date_month = balances.date_month
