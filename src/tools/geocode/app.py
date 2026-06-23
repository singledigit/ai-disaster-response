"""Geocode tool (deterministic).

Resolves a free-text location to coordinates and Census geographies
(state/county/place FIPS) using the U.S. Census Bureau Geocoder.

Strategy (in order):
  1. Census onelineaddress — works great for street addresses.
  2. Nominatim (OpenStreetMap) — handles neighborhoods/landmarks/place names.
     Returns lat/lon which we then pass to the Census coordinates endpoint
     to get authoritative FIPS codes.
REAL data. No LLM involved.
"""
import json
import logging
import urllib.parse
import urllib.request

logging.basicConfig()
log = logging.getLogger()
log.setLevel(logging.INFO)

GEOCODER_ADDRESS    = "https://geocoding.geo.census.gov/geocoder/geographies/onelineaddress"
GEOCODER_COORDS     = "https://geocoding.geo.census.gov/geocoder/geographies/coordinates"
NOMINATIM           = "https://nominatim.openstreetmap.org/search"

STATE_FIPS_TO_USPS = {
    "01": "AL", "02": "AK", "04": "AZ", "05": "AR", "06": "CA", "08": "CO",
    "09": "CT", "10": "DE", "11": "DC", "12": "FL", "13": "GA", "15": "HI",
    "16": "ID", "17": "IL", "18": "IN", "19": "IA", "20": "KS", "21": "KY",
    "22": "LA", "23": "ME", "24": "MD", "25": "MA", "26": "MI", "27": "MN",
    "28": "MS", "29": "MO", "30": "MT", "31": "NE", "32": "NV", "33": "NH",
    "34": "NJ", "35": "NM", "36": "NY", "37": "NC", "38": "ND", "39": "OH",
    "40": "OK", "41": "OR", "42": "PA", "44": "RI", "45": "SC", "46": "SD",
    "47": "TN", "48": "TX", "49": "UT", "50": "VT", "51": "VA", "53": "WA",
    "54": "WV", "55": "WI", "56": "WY", "72": "PR",
}


def _get(url, headers=None):
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "df-rescue/1.0", **(headers or {})},
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode())


def _census_address(location):
    """Census onelineaddress → addressMatches list (empty if no hit)."""
    params = urllib.parse.urlencode({
        "address": location,
        "benchmark": "Public_AR_Current",
        "vintage": "Current_Current",
        "format": "json",
    })
    data = _get(f"{GEOCODER_ADDRESS}?{params}")
    return data.get("result", {}).get("addressMatches", [])


def _nominatim(location):
    """Nominatim search → (lat, lon, display_name) or None."""
    params = urllib.parse.urlencode({
        "q": location,
        "format": "json",
        "limit": 1,
        "addressdetails": 1,
        "countrycodes": "us",
    })
    results = _get(f"{NOMINATIM}?{params}")
    if not results:
        return None
    r = results[0]
    return float(r["lat"]), float(r["lon"]), r.get("display_name", location)


def _census_coords(lat, lon):
    """Census coordinates endpoint → geographies dict."""
    params = urllib.parse.urlencode({
        "x": lon,
        "y": lat,
        "benchmark": "Public_AR_Current",
        "vintage": "Current_Current",
        "format": "json",
    })
    data = _get(f"{GEOCODER_COORDS}?{params}")
    return data.get("result", {}).get("geographies", {})


def _extract_geos(geos, result):
    """Pull state/county/place FIPS out of a Census geographies dict."""
    states = geos.get("States", [])
    if states:
        fips = states[0].get("STATE")
        result["stateFips"] = fips
        result["stateCode"] = STATE_FIPS_TO_USPS.get(fips)

    counties = geos.get("Counties", [])
    if counties:
        result["county"] = counties[0].get("NAME") or counties[0].get("BASENAME")
        result["countyFips"] = counties[0].get("COUNTY")

    places = (geos.get("Incorporated Places", [])
              or geos.get("Census Designated Places", []))
    if places:
        result["place"] = places[0].get("NAME") or places[0].get("BASENAME") or result["place"]
        result["placeFips"] = places[0].get("PLACE")


def handler(event, _context):
    location = (event or {}).get("location") or ""
    log.info("Geocoding location: %s", location)

    result = {
        "source": "US Census Geocoder (REAL)",
        "input": location,
        "matched": False,
        "place": location,
        "county": None,
        "stateCode": None,
        "stateFips": None,
        "countyFips": None,
        "placeFips": None,
        "lat": None,
        "lon": None,
    }

    try:
        # --- Strategy 1: Census onelineaddress (best for street addresses) ---
        matches = _census_address(location)
        if matches:
            m = matches[0]
            coords = m.get("coordinates", {})
            result["matched"] = True
            result["matchedAddress"] = m.get("matchedAddress")
            result["lat"] = coords.get("y")
            result["lon"] = coords.get("x")
            result["geocodeMethod"] = "census-address"
            _extract_geos(m.get("geographies", {}), result)
            log.info("Census address match: %s", result.get("matchedAddress"))
            return result

        # --- Strategy 2: Nominatim → Census coordinates ---
        log.info("Census address no match; trying Nominatim for: %s", location)
        nom = _nominatim(location)
        if nom:
            lat, lon, display = nom
            result["lat"] = lat
            result["lon"] = lon
            result["matched"] = True
            result["matchedAddress"] = display
            result["geocodeMethod"] = "nominatim+census-coords"
            log.info("Nominatim matched: %s (%s, %s)", display, lat, lon)

            # Reverse-geocode lat/lon → FIPS via Census coordinates endpoint
            geos = _census_coords(lat, lon)
            _extract_geos(geos, result)
            log.info("Geocoded: %s, %s (%s)", result["place"], result["stateCode"], result["county"])
            return result

        log.warning("No geocoder match for: %s", location)
        return result

    except Exception as exc:  # noqa: BLE001 — tool must degrade gracefully
        log.exception("Geocode failed: %s", exc)
        result["error"] = str(exc)
        return result
