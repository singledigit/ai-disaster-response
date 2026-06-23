"""Resource + cost tool (deterministic).

Given a disaster type and affected population, computes the resources required
(population / ratio), compares against on-hand inventory, and produces a cost
estimate. Reference data (ratios, inventory, unit costs) is MOCK data seeded in
DynamoDB. The math here is fully deterministic - no LLM.
"""
import json
import logging
import math
import os

import boto3

logging.basicConfig()
log = logging.getLogger()
log.setLevel(logging.INFO)

TABLE = os.environ["REFERENCE_TABLE_NAME"]
ddb = boto3.resource("dynamodb")
table = ddb.Table(TABLE)

SEVERITY_MULTIPLIER = {"minor": 0.6, "moderate": 1.0, "major": 1.4, "catastrophic": 1.8}


def _get(pk):
    return table.get_item(Key={"pk": pk}).get("Item")


def handler(event, _context):
    e = event or {}
    disaster_type = (e.get("disasterType") or "").lower()
    affected = int(e.get("affectedPopulation") or 0)
    severity = (e.get("severity") or "moderate").lower()
    mult = SEVERITY_MULTIPLIER.get(severity, 1.0)

    log.info("Resource calc: type=%s affected=%s severity=%s", disaster_type, affected, severity)

    out = {
        "source": "DF-Rescue reference data (MOCK ratios/inventory/costs)",
        "disasterType": disaster_type,
        "affectedPopulation": affected,
        "severity": severity,
        "severityMultiplier": mult,
        "lineItems": [],
        "totalEstimatedCost": 0,
        "notes": "",
    }

    disaster = _get(f"disaster#{disaster_type}")
    if not disaster:
        out["notes"] = f"No reference profile for disaster type '{disaster_type}'."
        return out

    required = disaster.get("requirements", [])
    total_cost = 0

    for res_name in required:
        res = _get(f"resource#{res_name}")
        if not res:
            continue
        per = int(res.get("servesPerUnit", 1)) or 1
        unit_cost = float(res.get("unitCostUsd", 0))
        on_hand = int(res.get("onHandUnits", 0))

        needed = max(1, math.ceil((affected / per) * mult))
        gap = max(0, needed - on_hand)
        line_cost = round(gap * unit_cost, 2)
        total_cost += line_cost

        out["lineItems"].append({
            "resource": res_name,
            "category": res.get("category", "general"),
            "ratio": f"1 unit per {per} people",
            "unitsNeeded": needed,
            "unitsOnHand": on_hand,
            "unitsToProcure": gap,
            "unitCostUsd": unit_cost,
            "lineCostUsd": line_cost,
        })

    out["lineItems"].sort(key=lambda x: x["lineCostUsd"], reverse=True)
    out["totalEstimatedCost"] = round(total_cost, 2)
    out["notes"] = (
        f"{len(out['lineItems'])} resource types required for a {severity} {disaster_type}. "
        f"Estimated procurement cost to close inventory gaps: ${total_cost:,.0f}."
    )
    log.info(out["notes"])
    return out
