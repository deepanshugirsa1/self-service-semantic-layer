-- Daily subscription state per customer.
--
-- Events are sparse, reporting is daily, so each event is expanded to the span
-- of days it remains in force. A customer carrying 0 MRR is present in this
-- model but not active: keeping the row is what lets the movement model see a
-- churn as a transition rather than as an absence.

with spine as (
    select cast(range as date) as date_day
    from range(
        date '{{ var("spine_start") }}',
        date '{{ var("spine_end") }}',
        interval 1 day
    )
),

state_spans as (
    select
        customer_id,
        event_date,
        plan,
        mrr_after,
        lead(event_date) over (
            partition by customer_id
            order by event_date, event_id
        ) as next_event_date
    from {{ ref('stg_subscription_events') }}
)

select
    spine.date_day,
    spans.customer_id,
    customers.is_internal,
    customers.signup_date,
    customers.signup_month,
    customers.region,
    spans.plan,
    spans.mrr_after            as mrr,
    spans.mrr_after > 0        as is_active
from state_spans as spans
inner join spine
    on spine.date_day >= spans.event_date
   and (spans.next_event_date is null or spine.date_day < spans.next_event_date)
inner join {{ ref('stg_customers') }} as customers
    on customers.customer_id = spans.customer_id
