"""History Agent (nondeterministic LLM + REAL tool).

An LLM agent that calls a deterministic OpenFEMA tool to pull real historical
disaster declarations for the affected state, then writes a short risk narrative.
Demonstrates an agent autonomously using a tool inside the durable workflow.
"""
import json
import logging
import os
import urllib.parse
import urllib.request

from strands import Agent, tool
from strands.models import BedrockModel

logging.basicConfig()
log = logging.getLogger()
log.setLevel(os.environ.get("LOG_LEVEL", "INFO"))

MODEL_ID = os.environ["BEDROCK_MODEL_ID"]

OPENFEMA = "https://www.fema.gov/api/open/v2/DisasterDeclarationsSummaries"

# FEMA incidentType vocabulary differs slightly from ours; map where needed.
FEMA_INCIDENT_TYPE = {
    "fire": "Fire",
    "flood": "Flood",
    "hurricane": "Hurricane",
    "tornado": "Tornado",
    "earthquake": "Earthquake",
    "tsunami": "Tsunami",
    "drought": "Drought",
    "blizzard": "Severe Storm",
}


@tool
def fema_disaster_history(state_code: str, incident_type: str) -> str:
    """Look up real historical FEMA disaster declarations for a US state.

    Args:
        state_code: Two-letter US state code, e.g. "TX".
        incident_type: Disaster type such as flood, fire, hurricane, tornado.

    Returns:
        A JSON string summarizing recent matching FEMA declarations
        (count, years, example titles). Real data from OpenFEMA.
    """
    state_code = (state_code or "").upper()
    fema_type = FEMA_INCIDENT_TYPE.get((incident_type or "").lower())

    filt = f"state eq '{state_code}'"
    if fema_type:
        filt += f" and incidentType eq '{fema_type}'"

    params = urllib.parse.urlencode({
        "$filter": filt,
        "$orderby": "declarationDate desc",
        "$top": "50",
        "$select": "femaDeclarationString,declarationDate,incidentType,declarationTitle,designatedArea",
    })
    url = f"{OPENFEMA}?{params}"
    req = urllib.request.Request(url, headers={"User-Agent": "df-rescue/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode())
    except Exception as exc:  # noqa: BLE001
        return json.dumps({"error": str(exc), "count": 0})

    records = data.get("DisasterDeclarationsSummaries", [])
    years = sorted({(r.get("declarationDate") or "")[:4] for r in records if r.get("declarationDate")}, reverse=True)
    titles = []
    seen = set()
    for r in records:
        t = r.get("declarationTitle")
        if t and t not in seen:
            seen.add(t)
            titles.append({"title": t, "date": (r.get("declarationDate") or "")[:10],
                           "type": r.get("incidentType")})
        if len(titles) >= 8:
            break

    return json.dumps({
        "source": "OpenFEMA DisasterDeclarationsSummaries (REAL)",
        "stateCode": state_code,
        "incidentTypeFilter": fema_type,
        "count": len(records),
        "yearsSpan": (f"{years[-1]}-{years[0]}" if years else None),
        "examples": titles,
    })


SYSTEM_PROMPT = """You are the History Agent in an emergency-response system.
Use the fema_disaster_history tool to retrieve REAL historical FEMA disaster
declarations for the affected state and disaster type. Then write a concise
(3-5 sentence) risk narrative: how often this kind of disaster has been federally
declared in this state, notable recent events, and what that history implies for
response planning. Cite that the data is from OpenFEMA. Do not invent numbers."""

_model = BedrockModel(model_id=MODEL_ID, temperature=0.3)
_agent = Agent(model=_model, system_prompt=SYSTEM_PROMPT, tools=[fema_disaster_history])


def handler(event, _context):
    e = event or {}
    state_code = e.get("stateCode") or ""
    disaster_type = e.get("disasterType") or ""
    county = e.get("county") or ""
    place = e.get("place") or ""

    prompt = (
        f"Disaster type: {disaster_type}. Affected area: {place}, {county}, {state_code}. "
        f"Look up the historical FEMA record for {disaster_type} in {state_code} and "
        f"summarize the risk context for responders."
    )
    log.info("History agent prompt: %s", prompt)

    try:
        result = _agent(prompt)
        narrative = str(result).strip()
    except Exception as exc:  # noqa: BLE001
        log.exception("History agent failed: %s", exc)
        narrative = f"Historical analysis unavailable ({exc})."

    return {
        "agent": "history (LLM + OpenFEMA tool)",
        "source": "OpenFEMA (REAL) via LLM agent",
        "stateCode": state_code,
        "disasterType": disaster_type,
        "narrative": narrative,
    }
