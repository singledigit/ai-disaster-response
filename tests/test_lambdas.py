"""
Integration tests — invoke deployed Lambdas directly via AWS SDK.
Each test asserts that outputs make real-world sense, not just that
the function returns without error.

Run:  pytest tests/test_lambdas.py -v --tb=short
Requires: AWS profile 'demo', region us-west-2, stack deployed.
"""
import json
import boto3
import pytest

REGION  = "us-west-2"
PROFILE = "demo"

FUNCTIONS = {
    "triage":     "df-rescue-TriageAgentFunction-yYrPo9NpjtOh",
    "geocode":    "df-rescue-GeocodeToolFunction-ckJR7FtOfsix",
    "weather":    "df-rescue-WeatherToolFunction-uKOkUIlH9xas",
    "population": "df-rescue-PopulationToolFunction-Z5TgbkTCf59k",
    "resources":  "df-rescue-ResourcesToolFunction-oeuUgTAPCKwF",
    "history":    "df-rescue-HistoryAgentFunction-l1lQUmenbTu5",
    "planner":    "df-rescue-PlannerAgentFunction-tXkjmJUEmloT",
}

session = boto3.Session(profile_name=PROFILE, region_name=REGION)
lam     = session.client("lambda")


def invoke(name, payload):
    resp = lam.invoke(
        FunctionName=FUNCTIONS[name],
        InvocationType="RequestResponse",
        Payload=json.dumps(payload).encode(),
    )
    body = json.loads(resp["Payload"].read())
    if resp.get("FunctionError"):
        pytest.fail(f"{name} FunctionError: {body}")
    return body


# ---------------------------------------------------------------------------
# Triage
# ---------------------------------------------------------------------------
class TestTriage:
    def test_wildfire_paradise_classifies_as_wildfire(self):
        r = invoke("triage", {"report": "A wildfire is spreading near Paradise, California"})
        assert r["disasterType"] == "wildfire", f"got {r['disasterType']}"

    def test_hurricane_miami_is_catastrophic_or_major(self):
        r = invoke("triage", {"report": "A catastrophic hurricane made landfall at Miami, Florida"})
        assert r["disasterType"] == "hurricane"
        assert r["severity"] in ("major", "catastrophic"), f"got {r['severity']}"
        assert r["stateCode"] == "FL"

    def test_tornado_fort_worth(self):
        r = invoke("triage", {"report": "We have had a tornado in downtown Fort Worth, TX"})
        assert r["disasterType"] == "tornado"
        assert r["stateCode"] == "TX"

    def test_flood_baton_rouge(self):
        r = invoke("triage", {"report": "Major flooding has hit Baton Rouge, Louisiana overnight"})
        assert r["disasterType"] == "flood"
        assert r["stateCode"] == "LA"
        assert r["severity"] in ("moderate", "major"), f"got {r['severity']}"

    def test_vague_fire_asks_clarification(self):
        r = invoke("triage", {"report": "There is a fire"})
        assert r.get("clarificationNeeded") is True, "should ask for clarification on vague report"


# ---------------------------------------------------------------------------
# Geocode
# ---------------------------------------------------------------------------
class TestGeocode:
    def test_paradise_ca_resolves(self):
        r = invoke("geocode", {"location": "Paradise, CA"})
        assert r.get("stateCode") == "CA", f"got stateCode={r.get('stateCode')}"
        assert "butte" in (r.get("county") or "").lower(), f"got county={r.get('county')}"

    def test_miami_fl_resolves(self):
        r = invoke("geocode", {"location": "Miami, FL"})
        assert r.get("stateCode") == "FL"
        assert r.get("lat") is not None
        assert r.get("lon") is not None

    def test_tenderloin_san_francisco(self):
        r = invoke("geocode", {"location": "Tenderloin, San Francisco, CA"})
        assert r.get("stateCode") == "CA"


# ---------------------------------------------------------------------------
# Population
# ---------------------------------------------------------------------------
class TestPopulation:
    def test_wildfire_moderate_butte_county_affects_thousands(self):
        # Butte County CA, wildfire moderate → should be well above 1
        r = invoke("population", {
            "stateFips": "06", "countyFips": "007", "placeFips": None,
            "place": "Paradise", "disasterType": "wildfire", "severity": "moderate",
        })
        affected = r.get("affectedPopulation", 0)
        assert affected > 1_000, f"wildfire moderate Butte County: expected >1000 affected, got {affected}"

    def test_hurricane_catastrophic_miami_affects_hundreds_of_thousands(self):
        # Miami-Dade ~2.7M pop, hurricane catastrophic → large fraction
        r = invoke("population", {
            "stateFips": "12", "countyFips": "086", "placeFips": None,
            "place": "Miami", "disasterType": "hurricane", "severity": "catastrophic",
        })
        affected = r.get("affectedPopulation", 0)
        assert affected > 100_000, f"hurricane catastrophic Miami: expected >100k, got {affected}"

    def test_minor_fire_urban_is_small(self):
        # Minor structure fire in San Francisco → block-level, small
        r = invoke("population", {
            "stateFips": "06", "countyFips": "075", "placeFips": None,
            "place": "San Francisco", "disasterType": "fire", "severity": "minor",
        })
        affected = r.get("affectedPopulation", 0)
        assert affected < 5_000, f"minor fire SF: expected <5000, got {affected}"

    def test_tornado_major_fort_worth(self):
        r = invoke("population", {
            "stateFips": "48", "countyFips": "439", "placeFips": None,
            "place": "Fort Worth", "disasterType": "tornado", "severity": "major",
        })
        affected = r.get("affectedPopulation", 0)
        assert affected > 500, f"tornado major Fort Worth: expected >500, got {affected}"


# ---------------------------------------------------------------------------
# Weather
# ---------------------------------------------------------------------------
class TestWeather:
    def test_returns_list_of_alerts(self):
        r = invoke("weather", {"stateCode": "CA", "area": "Butte County"})
        assert "alerts" in r or "activeAlerts" in r or isinstance(r.get("count"), int), \
            f"unexpected weather response shape: {list(r.keys())}"

    def test_no_crash_on_low_alert_state(self):
        r = invoke("weather", {"stateCode": "ND", "area": "Burleigh County"})
        assert r is not None


# ---------------------------------------------------------------------------
# Resources
# ---------------------------------------------------------------------------
class TestResources:
    def test_wildfire_returns_line_items(self):
        r = invoke("resources", {
            "disasterType": "wildfire", "affectedPopulation": 5000, "severity": "moderate",
        })
        assert len(r.get("lineItems", [])) > 0, "expected resource line items for wildfire"

    def test_cost_scales_with_population(self):
        small = invoke("resources", {"disasterType": "flood", "affectedPopulation": 100,  "severity": "moderate"})
        large = invoke("resources", {"disasterType": "flood", "affectedPopulation": 50000, "severity": "moderate"})
        assert large["totalEstimatedCost"] > small["totalEstimatedCost"], \
            "larger affected population should yield higher cost"

    def test_catastrophic_costs_more_than_minor(self):
        minor = invoke("resources", {"disasterType": "fire", "affectedPopulation": 1000, "severity": "minor"})
        catas = invoke("resources", {"disasterType": "fire", "affectedPopulation": 1000, "severity": "catastrophic"})
        assert catas["totalEstimatedCost"] >= minor["totalEstimatedCost"], \
            "catastrophic severity should cost at least as much as minor"

    def test_unknown_disaster_type_does_not_crash(self):
        r = invoke("resources", {"disasterType": "meteor", "affectedPopulation": 1000, "severity": "major"})
        assert r is not None
