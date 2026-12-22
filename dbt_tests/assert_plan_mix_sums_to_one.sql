-- Plan shares are computed over the same filtered population as MRR, so they
-- must sum to 1 on every date with revenue.

select date_day, sum(mrr_share) as total_share
from {{ ref('mart_kpi_daily') }}
group by date_day
having abs(sum(mrr_share) - 1) > 0.000001
