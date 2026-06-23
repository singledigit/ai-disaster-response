"""Damage Estimator Agent (nondeterministic LLM).

Given triage intel, geography, population data, and any user-supplied
clarification answers (e.g. "10 houses on west side"), produces a structured
damage estimate: structures at risk, dollar damage range, and infrastructure
impact. Runs in parallel with Resources so both feed the Planner.

When clarificationAnswers are present they override census-radius estimates —
a user who says "10 houses" is more accurate than a 800m circle.
"""
import json
import logging
import os
import re

from strands import Agent
from strands.models import BedrockModel

logging.basicConfig()
log = logging.getLogger()
log.setLevel(os.environ.get("LOG_LEVEL", "INFO"))

MODEL_ID = os.environ["BEDROCK_MODEL_ID"]

SYSTEM_PROMPT = """You are the Damage Estimator Agent in a disaster-response system.
Your job is to estimate physical and financial damage from a disaster.

You receive:
- triage: disaster type, severity, location, and any clarification answers supplied
  by the field reporter (e.g. "10 houses", "single family home", "3-story apartment")
- geography: place, county, state
- population: affectedPopulation, basePopulation, impact radius, Census source

CRITICAL: If triage.clarificationAnswers contains a structure count or description
(e.g. "10 houses", "apartment building", "commercial district"), USE THAT as the
primary basis for your estimate — it is first-hand field knowledge and more accurate
than any radius-based census estimate. Cite it explicitly.

Otherwise estimate based on disaster type, severity, and affected population.

Produce damage estimates as concrete ranges (low-high), not vague descriptions.
Reference average replacement costs:
- Single-family home: $250k–$400k to replace
- Apartment unit: $150k–$250k
- Commercial building: $1M–$10M depending on size
- Infrastructure (roads, utilities): 20-40% of structure damage total
- Vehicle: $30k average

Respond with ONLY a JSON object (no markdown fences):
{
  "structuresAtRisk": <integer>,
  "structureDescription": "brief description of structure type(s)",
  "estimatedDamageLow": <integer USD>,
  "estimatedDamageHigh": <integer USD>,
  "infrastructureImpact": "1-2 sentence description of roads, utilities, bridges affected",
  "displacedPersons": <integer>,
  "dataSource": "clarification-answers | census-radius-estimate | disaster-type-model",
  "notes": "1-2 sentences explaining the key assumptions"
}"""

_model = BedrockModel(model_id=MODEL_ID, temperature=0.3)
_agent = Agent(model=_model, system_prompt=SYSTEM_PROMPT)


def _extract_json(text):
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\n?", "", text)
        text = re.sub(r"\n?```$", "", text).strip()
    try:
        return json.loads(text)
    except Exception:  # noqa: BLE001
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if match:
            return json.loads(match.group(0))
        raise


def handler(event, _context):
    e = event or {}
    intel = {
        "triage":      e.get("triage"),
        "geography":   e.get("geo"),
        "population":  e.get("population"),
    }

    prompt = (
        "Estimate the physical and financial damage for this incident.\n\n"
        + json.dumps(intel, default=str)
    )
    log.info("DamageEstimator invoked for %s", e.get("triage", {}).get("disasterType"))

    try:
        result = _agent(prompt)
        estimate = _extract_json(str(result))
    except Exception as exc:  # noqa: BLE001
        log.exception("DamageEstimator failed: %s", exc)
        estimate = {
            "structuresAtRisk": 0,
            "structureDescription": "unknown",
            "estimatedDamageLow": 0,
            "estimatedDamageHigh": 0,
            "infrastructureImpact": f"Estimation unavailable: {exc}",
            "displacedPersons": 0,
            "dataSource": "error",
            "notes": "Damage estimation failed; review raw intelligence.",
        }

    estimate["agent"] = "damage-estimator (LLM)"
    return estimate
