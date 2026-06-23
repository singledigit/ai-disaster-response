"""
E2E scenario tests — chain triage → geocode → population → resources → planner
for 30 real-world incident reports and assert the final plan makes sense.

Run:  pytest tests/test_e2e_scenarios.py -v --tb=short -n auto
(install pytest-xdist for parallel: pip3 install pytest-xdist)
"""
import json
import boto3
from botocore.config import Config
import pytest

REGION  = "us-west-2"
PROFILE = "demo"

FUNCTIONS = {
    "triage":     "df-rescue-TriageAgentFunction-yYrPo9NpjtOh",
    "geocode":    "df-rescue-GeocodeToolFunction-ckJR7FtOfsix",
    "population": "df-rescue-PopulationToolFunction-Z5TgbkTCf59k",
    "resources":  "df-rescue-ResourcesToolFunction-oeuUgTAPCKwF",
    "planner":    "df-rescue-PlannerAgentFunction-tXkjmJUEmloT",
}

session    = boto3.Session(profile_name=PROFILE, region_name=REGION)
lam        = session.client("lambda")
lam_long   = session.client("lambda", config=Config(read_timeout=180))  # planner needs longer

# Lambdas that may take >60s (LLM inference under cold-start load)
LONG_TIMEOUT = {"planner", "triage", "history"}


def invoke(name, payload):
    client = lam_long if name in LONG_TIMEOUT else lam
    resp = client.invoke(
        FunctionName=FUNCTIONS[name],
        InvocationType="RequestResponse",
        Payload=json.dumps(payload).encode(),
    )
    body = json.loads(resp["Payload"].read())
    if resp.get("FunctionError"):
        pytest.fail(f"{name} FunctionError: {body}")
    return body


def run_scenario(report):
    """Run the full chain (minus weather/history for speed) and return a result dict."""
    triage = invoke("triage", {"report": report})
    if triage.get("clarificationNeeded"):
        return {"report": report, "triage": triage, "skipped": "clarificationNeeded"}

    geo = invoke("geocode", {"location": triage["location"]})

    pop = invoke("population", {
        "stateFips":    geo.get("stateFips"),
        "countyFips":   geo.get("countyFips"),
        "placeFips":    geo.get("placeFips"),
        "place":        geo.get("place") or triage["location"],
        "disasterType": triage["disasterType"],
        "severity":     triage["severity"],
    })

    resources = invoke("resources", {
        "disasterType":       triage["disasterType"],
        "affectedPopulation": pop.get("affectedPopulation", 1000),
        "severity":           triage["severity"],
    })

    plan = invoke("planner", {
        "report":    report,
        "triage":    triage,
        "geo":       geo,
        "weather":   {"alerts": [], "note": "skipped in e2e test"},
        "population": pop,
        "history":   {"narrative": "skipped in e2e test"},
        "resources": resources,
    })

    return {
        "report":    report,
        "triage":    triage,
        "geo":       geo,
        "pop":       pop,
        "resources": resources,
        "plan":      plan,
    }


# 30 scenarios: (id, report, expected_disaster_type, min_affected, must_contain_in_headline)
SCENARIOS = [
    # Wildfires
    ("wildfire_paradise",   "A wildfire is spreading rapidly near Paradise, California",                        "wildfire",   500,   None),
    ("wildfire_maui",       "Multiple wildfires have broken out across Maui, Hawaii",                           "wildfire",   100,   None),
    ("wildfire_austin",     "Wildfire threatening neighborhoods east of Austin, Texas",                         "wildfire",   100,   None),
    # Floods
    ("flood_baton_rouge",   "Major flooding has hit Baton Rouge, Louisiana overnight",                          "flood",      500,   None),
    ("flood_houston",       "Catastrophic flooding in Houston, Texas after 20 inches of rain",                  "flood",      5000,  None),
    ("flood_nashville",     "Flash flooding is inundating downtown Nashville, Tennessee",                       "flood",      200,   None),
    ("flood_phoenix",       "Monsoon flash flood warning in Phoenix, Arizona",                                  "flood",      100,   None),
    # Hurricanes
    ("hurricane_miami",     "A catastrophic hurricane made landfall at Miami, Florida",                         "hurricane",  50000, None),
    ("hurricane_nola",      "Hurricane with 130mph winds approaching New Orleans, Louisiana",                   "hurricane",  10000, None),
    ("hurricane_galveston", "Major hurricane landfall imminent at Galveston, Texas",                            "hurricane",  5000,  None),
    # Tornadoes
    ("tornado_fort_worth",  "We have had a tornado in downtown Fort Worth, TX",                                 "tornado",    200,   None),
    ("tornado_okc",         "Tornado touched down in Oklahoma City, Oklahoma causing significant damage",       "tornado",    500,   None),
    ("tornado_joplin",      "Large tornado has destroyed multiple neighborhoods in Joplin, Missouri",           "tornado",    500,   None),
    # Earthquakes
    ("quake_sf",            "Magnitude 6.8 earthquake struck San Francisco, California",                        "earthquake", 5000,  None),
    ("quake_seattle",       "Major earthquake hits Seattle, Washington — buildings collapsed downtown",          "earthquake", 2000,  None),
    ("quake_memphis",       "Significant earthquake along the New Madrid fault near Memphis, Tennessee",        "earthquake", 1000,  None),
    # Structure fires
    ("fire_tenderloin",     "Large apartment building fire in the Tenderloin, San Francisco, CA",               "fire",       1,     None),
    ("fire_chicago",        "Multi-story commercial building fire in the Loop, Chicago, Illinois",              "fire",       1,     None),
    # Tsunamis
    ("tsunami_oregon",      "Tsunami warning issued after major offshore earthquake near Portland, Oregon coast","tsunami",   500,   None),
    ("tsunami_alaska",      "Tsunami alert for coastal communities in Anchorage, Alaska",                       "tsunami",    100,   None),
    # Blizzards
    ("blizzard_denver",     "Severe blizzard has shut down Denver, Colorado with 4 feet of snow",               "blizzard",   100,   None),
    ("blizzard_buffalo",    "Catastrophic blizzard emergency declared in Buffalo, New York",                    "blizzard",   100,   None),
    # Droughts
    ("drought_california",  "Extreme drought emergency declared across Central Valley, California",              "drought",    100,   None),
    # Mixed / unusual locations
    ("wildfire_montana",    "Fast-moving wildfire near Billings, Montana threatening rural communities",        "wildfire",   50,    None),
    ("flood_vermont",       "Record flooding along the Connecticut River in Brattleboro, Vermont",              "flood",      50,    None),
    ("hurricane_carolinas", "Category 3 hurricane making landfall near Wilmington, North Carolina",             "hurricane",  2000,  None),
    ("quake_anchorage",     "Major earthquake hits Anchorage, Alaska — widespread structural damage reported",  "earthquake", 1000,  None),
    ("tornado_alabama",     "Tornado outbreak with multiple twisters touching down near Birmingham, Alabama",   "tornado",    200,   None),
    ("wildfire_nm",         "Wildfire burning out of control near Santa Fe, New Mexico",                        "wildfire",   50,    None),
    ("flood_midwest",       "Levee breach causing major flooding in St. Louis, Missouri",                       "flood",      1000,  None),
]


@pytest.mark.parametrize("scenario_id,report,expected_type,min_affected,headline_contains", SCENARIOS, ids=[s[0] for s in SCENARIOS])
def test_scenario(scenario_id, report, expected_type, min_affected, headline_contains):
    result = run_scenario(report)

    if result.get("skipped"):
        pytest.skip(f"triage asked for clarification: {result['triage'].get('clarificationQuestions')}")

    triage = result["triage"]
    pop    = result["pop"]
    plan   = result["plan"]

    # 1. Disaster type is correct
    assert triage["disasterType"] == expected_type, \
        f"[{scenario_id}] expected disasterType={expected_type}, got {triage['disasterType']}"

    # 2. State code was resolved
    assert triage.get("stateCode"), \
        f"[{scenario_id}] triage missing stateCode"

    # 3. Affected population is above floor
    affected = pop.get("affectedPopulation", 0)
    assert affected >= min_affected, \
        f"[{scenario_id}] affectedPopulation={affected}, expected >={min_affected}"

    # 4. Plan has all required keys
    for key in ("headline", "situationOverview", "phases", "priorityResources", "costSummary", "risksAndCaveats"):
        assert key in plan, f"[{scenario_id}] plan missing key '{key}'"

    # 5. Plan has 3 phases
    assert len(plan.get("phases", [])) == 3, \
        f"[{scenario_id}] expected 3 phases, got {len(plan.get('phases', []))}"

    # 6. Each phase has actions
    for phase in plan["phases"]:
        assert len(phase.get("actions", [])) > 0, \
            f"[{scenario_id}] phase '{phase.get('name')}' has no actions"

    # 7. Risks and caveats are non-empty
    assert len(plan.get("risksAndCaveats", [])) > 0, \
        f"[{scenario_id}] plan has no risksAndCaveats"

    # 8. Optional: headline contains expected text
    if headline_contains:
        assert headline_contains.lower() in plan["headline"].lower(), \
            f"[{scenario_id}] headline '{plan['headline']}' doesn't contain '{headline_contains}'"

    # Print a one-line summary for eyeballing
    print(f"\n[{scenario_id}] {triage['disasterType']} {triage['severity']} | "
          f"affected={affected:,} | cost=${result['resources'].get('totalEstimatedCost',0):,.0f} | "
          f"{plan['headline']}")
