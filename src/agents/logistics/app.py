"""Logistics Agent (nondeterministic LLM).

Takes the approved resource list, geography, and action plan and produces an
operational deployment plan: where to stage equipment, which routes to use,
which facilities to activate as staging areas or shelters.

Runs after Planner so it has the full action plan as context.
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

SYSTEM_PROMPT = """You are the Logistics Agent in a disaster-response system.
Your job is to translate a high-level action plan into an operational deployment plan.

You receive: triage, geography, population, resources (line items + cost), and the
finalized action plan from the Planner Agent.

Produce a practical logistics plan with:
- Staging areas: where to pre-position equipment and personnel (use real facility types
  for this geography: fairgrounds, high schools, fire stations, community centers)
- Access routes: primary and alternate ingress/egress considering likely disaster impact
- Shelter locations: candidate facilities for displaced persons
- Coordination priorities: which agencies to contact first and in what order (local fire,
  county OES, state emergency management, FEMA, NGOs like Red Cross)
- Supply chain notes: which resource categories have longest lead times or special
  handling requirements

Be specific to the actual location and disaster type. Reference the geography data.
Do not invent street addresses — use facility types and general directions.

Respond with ONLY a JSON object (no markdown fences):
{
  "stagingAreas": [
    {"name": "...", "type": "fairgrounds|high school|fire station|...", "purpose": "...", "note": "..."}
  ],
  "accessRoutes": {
    "primary": "...",
    "alternate": "...",
    "avoidZones": "..."
  },
  "shelterLocations": ["..."],
  "coordinationSequence": ["..."],
  "supplyChainNotes": "...",
  "logisticsSummary": "2-3 sentence operational overview"
}"""

_model = BedrockModel(model_id=MODEL_ID, temperature=0.4)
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
        "triage":     e.get("triage"),
        "geography":  e.get("geo"),
        "population": e.get("population"),
        "resources":  e.get("resources"),
        "plan":       e.get("plan"),
    }

    prompt = (
        "Build the operational logistics deployment plan for this incident.\n\n"
        + json.dumps(intel, default=str)
    )
    log.info("Logistics invoked for %s", e.get("triage", {}).get("disasterType"))

    try:
        result = _agent(prompt)
        logistics = _extract_json(str(result))
    except Exception as exc:  # noqa: BLE001
        log.exception("Logistics failed: %s", exc)
        logistics = {
            "stagingAreas": [],
            "accessRoutes": {"primary": "", "alternate": "", "avoidZones": ""},
            "shelterLocations": [],
            "coordinationSequence": [],
            "supplyChainNotes": f"Logistics planning unavailable: {exc}",
            "logisticsSummary": "Logistics plan generation failed; refer to action plan.",
        }

    logistics["agent"] = "logistics (LLM)"
    return logistics
