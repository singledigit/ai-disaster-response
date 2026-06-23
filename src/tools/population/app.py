"""Population tool (deterministic).

Estimates affected population using:
  1. Census ACS 5-year for base county/place population (REAL)
  2. A radius derived from disaster type + severity (defaults table)
  3. TIGER county land area to convert radius → affected fraction

This gives a far more realistic estimate than a flat percentage.
"""
import json
import logging
import math
import os
import urllib.parse
import urllib.request

logging.basicConfig()
log = logging.getLogger()
log.setLevel(logging.INFO)

ACS_BASE    = "https://api.census.gov/data/2022/acs/acs5"
TIGER_BASE  = "https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/State_County/MapServer/19/query"
POP_VAR     = "B01003_001E"
CENSUS_KEY  = os.environ.get("CENSUS_API_KEY", "")

# Affected radius in meters keyed by (disaster_type_lower, severity_lower).
# Structure fires are tight (block-level); hurricanes span metro regions.
RADIUS_M = {
    ("fire",        "low"):      200,
    ("fire",        "medium"):   400,
    ("fire",        "high"):     800,
    ("fire",        "critical"): 1_600,
    ("wildfire",    "low"):     3_000,
    ("wildfire",    "medium"):  8_000,
    ("wildfire",    "high"):   20_000,
    ("wildfire",    "critical"):50_000,
    ("tornado",     "low"):      500,
    ("tornado",     "medium"):  1_500,
    ("tornado",     "high"):    3_000,
    ("tornado",     "critical"):5_000,
    ("flood",       "low"):     2_000,
    ("flood",       "medium"):  5_000,
    ("flood",       "high"):   10_000,
    ("flood",       "critical"):20_000,
    ("hurricane",   "low"):    30_000,
    ("hurricane",   "medium"): 60_000,
    ("hurricane",   "high"):  100_000,
    ("hurricane",   "critical"):150_000,
    ("earthquake",  "low"):     5_000,
    ("earthquake",  "medium"): 15_000,
    ("earthquake",  "high"):   30_000,
    ("earthquake",  "critical"):80_000,
    ("tsunami",     "low"):     5_000,
    ("tsunami",     "medium"): 15_000,
    ("tsunami",     "high"):   30_000,
    ("tsunami",     "critical"):60_000,
    ("explosion",   "low"):      200,
    ("explosion",   "medium"):   500,
    ("explosion",   "high"):    1_000,
    ("explosion",   "critical"):2_000,
    ("hazmat",      "low"):      500,
    ("hazmat",      "medium"):  1_500,
    ("hazmat",      "high"):    4_000,
    ("hazmat",      "critical"):8_000,
}
DEFAULT_RADIUS_M = 2_000


_SEV_NORM = {
    "minor": "low", "low": "low",
    "moderate": "medium", "medium": "medium",
    "major": "high", "high": "high",
    "catastrophic": "critical", "critical": "critical",
}

def _pick_radius(disaster_type, severity):
    dt  = (disaster_type or "").lower().strip().split()[0]
    sev = _SEV_NORM.get((severity or "medium").lower().strip(), "medium")
    return (RADIUS_M.get((dt, sev))
            or RADIUS_M.get((dt, "medium"))
            or DEFAULT_RADIUS_M)


def _fmt_radius(m):
    return f"{m:,}m" if m < 1_000 else f"{m/1000:.1f}km"


def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "df-rescue/1.0"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        raw = resp.read().decode()
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Non-JSON response: {raw[:200]!r}") from exc


def _acs_fetch(params_str):
    # Census ACS requires literal colons in 'for' and 'in' — must NOT percent-encode
    key_param = f"&key={CENSUS_KEY}" if CENSUS_KEY else ""
    return _get(f"{ACS_BASE}?{params_str}{key_param}")


def _place_pop(state_fips, place_fips):
    rows = _acs_fetch(f"get=NAME,{POP_VAR}&for=place:{place_fips}&in=state:{state_fips}")
    return rows[1][0], int(rows[1][1])


def _county_pop(state_fips, county_fips):
    rows = _acs_fetch(f"get=NAME,{POP_VAR}&for=county:{county_fips}&in=state:{state_fips}")
    return rows[1][0], int(rows[1][1])


def _county_area_m2(state_fips, county_fips):
    """TIGER REST API → county land area in square meters."""
    params = urllib.parse.urlencode({
        "where":          f"STATE='{state_fips}' AND COUNTY='{county_fips}'",
        "outFields":      "AREALAND",
        "returnGeometry": "false",
        "f":              "json",
    })
    data  = _get(f"{TIGER_BASE}?{params}")
    feats = data.get("features", [])
    if feats:
        val = feats[0].get("attributes", {}).get("AREALAND")
        return int(val) if val is not None else None
    return None


def handler(event, _context):
    e             = event or {}
    state_fips    = e.get("stateFips")
    county_fips   = e.get("countyFips")
    place_fips    = e.get("placeFips")
    disaster_type = e.get("disasterType", "")
    severity      = e.get("severity", "medium")

    radius_m = _pick_radius(disaster_type, severity)

    out = {
        "source":                  "US Census ACS 5-year (REAL)",
        "geographyName":           e.get("place"),
        "basePopulation":          None,
        "populationBasis":         None,
        "affectedPopulation":      None,
        "affectedRadiusMeters":    radius_m,
        "affectedRadiusLabel":     _fmt_radius(radius_m),
        "affectedFraction":        None,
        "notes":                   "",
    }

    try:
        # --- 1. Base population ---
        name, pop = None, None

        if state_fips and place_fips:
            try:
                name, pop = _place_pop(state_fips, place_fips)
                out["populationBasis"] = "incorporated place"
            except Exception as exc:
                log.warning("Place pop lookup failed (%s); falling back to county.", exc)

        if pop is None and state_fips and county_fips:
            name, pop = _county_pop(state_fips, county_fips)
            out["populationBasis"] = "county"

        if pop is None:
            out["notes"]           = "No Census geography resolved; using demo fallback."
            out["populationBasis"] = "fallback estimate (MOCK)"
            pop  = 100_000
            name = e.get("place") or "affected area"

        # --- 2. County land area → affected fraction ---
        area_m2          = None
        fraction_method  = "flat-fallback"

        if state_fips and county_fips:
            try:
                area_m2 = _county_area_m2(state_fips, county_fips)
            except Exception as exc:
                log.warning("TIGER area lookup failed (%s); using fallback fraction.", exc)

        if area_m2 and area_m2 > 0:
            affected_fraction = min(1.0, math.pi * radius_m ** 2 / area_m2)
            fraction_method   = "radius-area"
            log.info("County area %.1f km²; radius %s → %.2f%% affected",
                     area_m2 / 1e6, _fmt_radius(radius_m), affected_fraction * 100)
        else:
            # Fallback: treat radius as fraction of a generic 50km² urban area
            affected_fraction = min(1.0, math.pi * radius_m ** 2 / (50 * 1e6))
            fraction_method   = "radius-generic-urban"
            log.warning("No area data; using generic 50 km² urban estimate.")

        # --- 3. Derive affected count ---
        affected = max(1, int(round(pop * affected_fraction)))
        out["geographyName"]       = name
        out["basePopulation"]      = pop
        out["affectedPopulation"]  = affected
        out["affectedFraction"]    = round(affected_fraction, 4)
        out["fractionMethod"]      = fraction_method
        out["notes"] = (
            f"{name}: {pop:,} total; {_fmt_radius(radius_m)} impact radius → "
            f"~{affected_fraction*100:.1f}% ({affected:,} people) estimated directly affected."
        )
        log.info(out["notes"])
        return out

    except Exception as exc:
        log.exception("Population lookup failed: %s", exc)
        out["error"]              = str(exc)
        out["basePopulation"]     = 100_000
        out["affectedPopulation"] = int(100_000 * 0.15)
        out["populationBasis"]    = "fallback estimate (MOCK)"
        out["notes"]              = f"Population lookup failed ({exc}); used demo fallback."
        return out
