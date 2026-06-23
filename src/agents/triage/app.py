"""Triage Agent (nondeterministic LLM).

Parses a free-text incident report into a structured triage record:
disaster type, location, severity, and a short situational summary.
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

DISASTER_TYPES = [
    "flood", "fire", "wildfire", "hurricane", "tornado", "earthquake",
    "tsunami", "drought", "blizzard",
]

SYSTEM_PROMPT = f"""You are the Triage Agent in an emergency-response system.
Read a first-responder's free-text report and extract a structured triage record.

Rules:
- disasterType MUST be one of: {", ".join(DISASTER_TYPES)}. Pick the closest.
- location: the most specific place named, always including the city and US state
  abbreviation (e.g. "Tenderloin, San Francisco, CA" or "downtown Fort Worth, TX").
  If only a neighborhood or landmark is given, resolve it to its city and state.
- stateCode: the 2-letter USPS state abbreviation (e.g. "CA", "TX"). Derive from
  location. Return null only if truly unknown.
- severity: one of minor, moderate, major, catastrophic. Infer from the report;
  default to moderate if unclear.
- summary: one or two sentences restating the situation neutrally.
- clarificationNeeded: set to true if ANY of the following are true:
    * The location is completely unresolvable (no city, no state, no named place)
    * The disaster type cannot be determined at all
    * The severity cannot be reasonably inferred (e.g. report says only "there is a fire"
      with no cues about scale, casualties, spread, or urgency — do NOT default to moderate
      in this case, ask instead)
  Do NOT ask if the report contains clear cues like "catastrophic", "building collapsed",
  "spreading fast", "contained", "minor", "multiple casualties", etc.
- clarificationQuestions: if clarificationNeeded is true, a list of question objects
  with "id" (snake_case field name) and "question" (clear, specific human-readable ask).
  Only ask for what is genuinely unknown. Common ids: "location", "disasterType",
  "severity". For severity ask something like: "How large is the fire? (e.g. single
  room, whole building, multiple buildings, spreading to nearby structures)"

Respond with ONLY a JSON object, no prose, no markdown fences:
{{"disasterType":"...","location":"...","stateCode":"...","severity":"...","summary":"...","clarificationNeeded":false,"clarificationQuestions":[]}}"""

_model = BedrockModel(model_id=MODEL_ID, temperature=0.2)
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
    report = (event or {}).get("report") or ""
    log.info("Triage report: %s", report)

    result = _agent(report)
    text = str(result)

    try:
        data = _extract_json(text)
    except Exception as exc:  # noqa: BLE001
        log.exception("Triage JSON parse failed: %s", exc)
        data = {
            "disasterType": "tornado",
            "location": report[:120],
            "severity": "moderate",
            "summary": report[:300],
        }

    dt = (data.get("disasterType") or "").lower()
    if dt not in DISASTER_TYPES:
        # Try to salvage "wildfire" buried in a longer string before falling back
        dt = next((t for t in DISASTER_TYPES if t in dt), "tornado")
    data["disasterType"] = dt
    data.setdefault("severity", "moderate")
    data.setdefault("location", report[:120])
    data.setdefault("summary", report[:300])
    data.setdefault("clarificationNeeded", False)
    data.setdefault("clarificationQuestions", [])
    data["agent"] = "triage (LLM)"

    log.info("Triage result: %s", data)
    return data
