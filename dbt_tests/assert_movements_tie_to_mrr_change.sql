-- The waterfall must reconcile: opening plus every movement equals closing.
-- If this fails, a movement is being double counted or dropped, which is the
-- failure the "downgrade to zero is churn" rule exists to prevent.

select
    date_month,
    opening_mrr,
    closing_mrr,
    opening_mrr
        + new_mrr + expansion_mrr + contraction_mrr + churned_mrr + reactivation_mrr
        as derived_closing,
    abs(
        closing_mrr - (
            opening_mrr
            + new_mrr + expansion_mrr + contraction_mrr + churned_mrr + reactivation_mrr
        )
    ) as variance
from {{ ref('mart_mrr_movement_monthly') }}
where abs(
    closing_mrr - (
        opening_mrr
        + new_mrr + expansion_mrr + contraction_mrr + churned_mrr + reactivation_mrr
    )
) > 0.01
