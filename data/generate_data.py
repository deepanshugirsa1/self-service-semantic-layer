"""Deterministic subscription source generator.

Writes the two raw sources the warehouse models read. Seeded, so the same
command always produces the same warehouse and CI can assert on exact numbers.

It deliberately plants the situations the metric registry calls out as edge
cases, because a metric definition that is never exercised is a comment:

  * internal accounts, which every revenue metric excludes
  * downgrades that land on zero MRR, which are churn and not contraction
  * reactivations after a gap
  * signup cohorts younger than the retention window, which must be excluded
    from retention rather than reported as low
"""
from __future__ import annotations

import csv
import random
from datetime import date, timedelta
from pathlib import Path

SEED = 42
START = date(2025, 10, 1)
DAYS = 426                      # about fourteen months
N_CUSTOMERS = 2000
INTERNAL_SHARE = 0.03
RAW = Path(__file__).resolve().parent / "raw"

PLANS = {"starter": 49, "team": 199, "business": 599, "enterprise": 1800}
PLAN_ORDER = ["starter", "team", "business", "enterprise"]
REGIONS = ["NA", "EMEA", "APAC"]


def generate() -> dict:
    rng = random.Random(SEED)
    RAW.mkdir(parents=True, exist_ok=True)
    end = START + timedelta(days=DAYS - 1)

    customers, events = [], []
    event_id = 0
    planted = {"internal": 0, "downgrade_to_zero": 0, "reactivation": 0, "immature_cohort": 0}

    for i in range(1, N_CUSTOMERS + 1):
        customer_id = f"cus_{i:05d}"
        signup = START + timedelta(days=rng.randrange(DAYS))
        is_internal = rng.random() < INTERNAL_SHARE
        if is_internal:
            planted["internal"] += 1
        if (end - signup).days < 30:
            planted["immature_cohort"] += 1

        customers.append({
            "customer_id": customer_id,
            "signup_date": signup.isoformat(),
            "region": rng.choice(REGIONS),
            "is_internal": str(is_internal).lower(),
        })

        plan_idx = rng.choices(range(4), weights=[45, 32, 18, 5])[0]
        plan = PLAN_ORDER[plan_idx]
        event_id += 1
        events.append({
            "event_id": f"evt_{event_id:07d}",
            "customer_id": customer_id,
            "event_date": signup.isoformat(),
            "event_type": "activate",
            "plan": plan,
            "mrr_after": PLANS[plan],
        })

        cursor = signup
        active = True
        while True:
            cursor += timedelta(days=rng.randrange(25, 95))
            if cursor > end:
                break

            if not active:
                # reactivation
                if rng.random() < 0.45:
                    plan_idx = rng.choices(range(4), weights=[50, 30, 15, 5])[0]
                    plan = PLAN_ORDER[plan_idx]
                    event_id += 1
                    events.append({
                        "event_id": f"evt_{event_id:07d}",
                        "customer_id": customer_id,
                        "event_date": cursor.isoformat(),
                        "event_type": "reactivate",
                        "plan": plan,
                        "mrr_after": PLANS[plan],
                    })
                    active = True
                    planted["reactivation"] += 1
                continue

            roll = rng.random()
            if roll < 0.14:
                # cancellation, recorded as a move to zero MRR
                event_id += 1
                events.append({
                    "event_id": f"evt_{event_id:07d}",
                    "customer_id": customer_id,
                    "event_date": cursor.isoformat(),
                    "event_type": "cancel",
                    "plan": plan,
                    "mrr_after": 0,
                })
                active = False
            elif roll < 0.20 and plan_idx > 0:
                # a downgrade all the way to zero: churn, not contraction
                event_id += 1
                events.append({
                    "event_id": f"evt_{event_id:07d}",
                    "customer_id": customer_id,
                    "event_date": cursor.isoformat(),
                    "event_type": "downgrade",
                    "plan": plan,
                    "mrr_after": 0,
                })
                active = False
                planted["downgrade_to_zero"] += 1
            elif roll < 0.46 and plan_idx < 3:
                plan_idx += 1
                plan = PLAN_ORDER[plan_idx]
                event_id += 1
                events.append({
                    "event_id": f"evt_{event_id:07d}",
                    "customer_id": customer_id,
                    "event_date": cursor.isoformat(),
                    "event_type": "upgrade",
                    "plan": plan,
                    "mrr_after": PLANS[plan],
                })
            elif roll < 0.60 and plan_idx > 0:
                plan_idx -= 1
                plan = PLAN_ORDER[plan_idx]
                event_id += 1
                events.append({
                    "event_id": f"evt_{event_id:07d}",
                    "customer_id": customer_id,
                    "event_date": cursor.isoformat(),
                    "event_type": "downgrade",
                    "plan": plan,
                    "mrr_after": PLANS[plan],
                })

    events.sort(key=lambda e: (e["event_date"], e["customer_id"]))

    with (RAW / "customers.csv").open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(customers[0]))
        writer.writeheader()
        writer.writerows(customers)

    with (RAW / "subscription_events.csv").open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(events[0]))
        writer.writeheader()
        writer.writerows(events)

    summary = {
        "seed": SEED,
        "start_date": START.isoformat(),
        "end_date": end.isoformat(),
        "customers": len(customers),
        "events": len(events),
        "planted": planted,
    }
    return summary


if __name__ == "__main__":
    import json
    print(json.dumps(generate(), indent=2))
