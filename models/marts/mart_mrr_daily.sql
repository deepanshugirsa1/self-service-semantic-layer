-- Serves: mrr, arr, active_customers, arpu
--
-- ARPU divides by nullif(count, 0) so an empty day reports null rather than 0.
-- A zero would be averaged downstream as if it were a real reading.

select
    date_day,
    sum(mrr)                                        as mrr,
    sum(mrr) * 12                                   as arr,
    count(distinct customer_id)                     as active_customers,
    sum(mrr) / nullif(count(distinct customer_id), 0) as arpu
from {{ ref('int_customer_daily') }}
where is_active
  and not is_internal
group by date_day
