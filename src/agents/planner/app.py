"""Planner Agent (nondeterministic LLM).

Synthesizes the triage, geography, weather, population, history, and resource/cost
intelligence gathered by the durable workflow into a structured, phased action plan.
Uses the Strands Agents SDK over Amazon Bedrock (Claude Sonnet 4.6).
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

SYSTEM_PROMPT = """You are the Planner Agent, the lead emergency-management
coordinator in a disaster-response system. You are given structured intelligence
already gathered by specialist agents and tools: triage, geography, live weather
alerts, affected population, historical risk, and a resource/cost estimate.

Produce a decisive, phased action plan. Be specific and reference the numbers you
were given (population, resource units, cost, structures at risk). Do NOT invent data not provided.

If damageEstimate is present, use structuresAtRisk and the dollar range to anchor your
costSummary and priorityResources. If damageEstimate.dataSource is "clarification-answers"
it is more accurate than census estimates — give it higher weight.

If triage.clarificationAnswers is present, treat those answers as confirmed facts
about the incident (e.g. fire scale, structure type) and use them to sharpen the
plan — do NOT list them as uncertainties in risksAndCaveats.

Respond with ONLY a JSON object (no markdown fences) in exactly this shape:
{
  "headline": "one-line situation headline",
  "situationOverview": "2-3 sentence overview tying together location, scale, weather, history",
  "phases": [
    {"name": "Immediate (0-24h)", "actions": ["...", "..."]},
    {"name": "Short-term (1-3 days)", "actions": ["...", "..."]},
    {"name": "Recovery (3+ days)", "actions": ["...", "..."]}
  ],
  "priorityResources": ["top 3-5 resources to mobilize first, with unit counts"],
  "costSummary": "one sentence on the estimated cost and biggest cost drivers",
  "risksAndCaveats": ["key uncertainties or watch-items, including weather"]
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
        "originalReport": e.get("report"),
        "triage": e.get("triage"),
        "geography": e.get("geo"),
        "weather": e.get("weather"),
        "population": e.get("population"),
        "history": e.get("history"),
        "resourcesAndCost": e.get("resources"),
        "damageEstimate": e.get("damage"),
    }

    prompt = (
        "Here is the gathered intelligence as JSON. Build the action plan.\n\n"
        + json.dumps(intel, default=str)
    )
    log.info("Planner invoked")

    try:
        result = _agent(prompt)
        plan = _extract_json(str(result))
    except Exception as exc:  # noqa: BLE001
        log.exception("Planner failed: %s", exc)
        plan = {
            "headline": "Action plan generation degraded",
            "situationOverview": f"Planner error: {exc}",
            "phases": [],
            "priorityResources": [],
            "costSummary": "",
            "risksAndCaveats": ["Plan synthesis failed; review raw intelligence."],
        }

    plan["agent"] = "planner (LLM)"
    return plan
