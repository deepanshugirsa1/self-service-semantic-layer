-- Serves: plan_mix_share, mrr, active_customers, arpu (plan grain)
--
-- The share denominator is the same filtered population as the numerator, so
-- shares sum to 1 on every date. Mixing filters between the two is how a plan
-- mix chart quietly stops adding up.

select
    date_day,
    plan,
    count(distinct customer_id)                       as subscriber_count,
    sum(mrr)                                          as total_mrr,
    sum(mrr) / nullif(count(distinct customer_id), 0) as arpu,
    sum(mrr) / nullif(sum(sum(mrr)) over (partition by date_day), 0) as mrr_share
from {{ ref('int_customer_daily') }}
where is_active
  and not is_internal
group by date_day, plan
