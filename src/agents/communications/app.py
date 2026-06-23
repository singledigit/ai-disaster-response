"""Communications Agent (nondeterministic LLM).

Takes the completed action plan, triage, and geography and drafts the actual
public-facing communications: evacuation order, press release, social media
alerts, and shelter-in-place notice where applicable.

Runs in parallel with Logistics after the Planner completes.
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

SYSTEM_PROMPT = """You are the Communications Agent in a disaster-response system.
You draft public-facing emergency communications based on the incident plan.

You receive: triage (type, severity, location, summary), geography, population,
and the finalized action plan from the Planner Agent.

Draft ONLY the communications appropriate for this specific disaster type and severity.
- For evacuations (wildfire, hurricane, tsunami, flood): write an evacuation order
- For shelter-in-place scenarios (chemical spill component, blizzard, certain earthquakes):
  write a shelter-in-place notice instead of or in addition to evacuation
- Always write: a press release and 2 social media posts (one for X/Twitter ≤280 chars,
  one for Facebook ≤500 chars)
- For catastrophic events (severity=catastrophic or critical): also include a
  presidential/gubernatorial declaration request summary

Tone: official, clear, and calm. No jargon. Include the location and disaster type
prominently. Use real place names from the geography data. Do not invent hotline numbers.

Respond with ONLY a JSON object (no markdown fences):
{
  "evacuationOrder": "full text, or null if not applicable",
  "shelterInPlaceNotice": "full text, or null if not applicable",
  "pressRelease": "full text (3-5 paragraphs)",
  "socialMedia": {
    "twitter": "≤280 char post",
    "facebook": "≤500 char post"
  },
  "declarationRequestSummary": "summary for federal/state declaration request, or null if not applicable",
  "communicationsSummary": "1 sentence describing which communications were drafted"
}"""

_model = BedrockModel(model_id=MODEL_ID, temperature=0.5)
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
        "plan":       e.get("plan"),
    }

    prompt = (
        "Draft the public emergency communications for this incident.\n\n"
        + json.dumps(intel, default=str)
    )
    log.info("Communications invoked for %s", e.get("triage", {}).get("disasterType"))

    try:
        result = _agent(prompt)
        comms = _extract_json(str(result))
    except Exception as exc:  # noqa: BLE001
        log.exception("Communications failed: %s", exc)
        comms = {
            "evacuationOrder": None,
            "shelterInPlaceNotice": None,
            "pressRelease": f"Communications drafting unavailable: {exc}",
            "socialMedia": {"twitter": "", "facebook": ""},
            "declarationRequestSummary": None,
            "communicationsSummary": "Communications drafting failed.",
        }

    comms["agent"] = "communications (LLM)"
    return comms
