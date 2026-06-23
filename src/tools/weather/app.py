"""Weather tool (deterministic).

Fetches active NWS alerts for the incident's state from api.weather.gov,
optionally narrowed to the affected county. REAL data. No LLM involved.
"""
import json
import logging
import urllib.parse
import urllib.request

logging.basicConfig()
log = logging.getLogger()
log.setLevel(logging.INFO)

NWS_BASE = "https://api.weather.gov"
MAX_ALERTS = 15


def _fetch(url):
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "df-rescue/1.0 (disaster-response-demo)",
                 "Accept": "application/geo+json"},
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode())


def handler(event, _context):
    state_code = ((event or {}).get("stateCode") or "").upper()
    area = (event or {}).get("area")
    log.info("Fetching NWS alerts for state=%s area=%s", state_code, area)

    out = {
        "source": "National Weather Service api.weather.gov (REAL)",
        "stateCode": state_code,
        "alertCount": 0,
        "alerts": [],
        "summary": "",
    }

    if not state_code or len(state_code) != 2:
        out["summary"] = "No valid state code available; weather alerts skipped."
        return out

    try:
        url = f"{NWS_BASE}/alerts/active?{urllib.parse.urlencode({'area': state_code})}"
        data = _fetch(url)
        features = data.get("features", [])

        alerts = []
        for f in features[: MAX_ALERTS * 2]:
            p = f.get("properties", {})
            alerts.append({
                "event": p.get("event"),
                "severity": p.get("severity"),
                "urgency": p.get("urgency"),
                "area": p.get("areaDesc"),
                "headline": p.get("headline"),
                "effective": p.get("effective"),
                "expires": p.get("expires"),
            })

        # Prefer alerts whose areaDesc mentions the affected county.
        if area:
            county_kw = area.replace("County", "").strip().lower()
            alerts.sort(key=lambda a: 0 if county_kw and county_kw in (a.get("area") or "").lower() else 1)

        alerts = alerts[:MAX_ALERTS]
        out["alertCount"] = len(alerts)
        out["alerts"] = alerts

        if alerts:
            events = sorted({a["event"] for a in alerts if a.get("event")})
            out["summary"] = (
                f"{len(alerts)} active NWS alert(s) for {state_code}: "
                + ", ".join(events)
            )
        else:
            out["summary"] = f"No active NWS alerts for {state_code}."

        log.info(out["summary"])
        return out

    except Exception as exc:  # noqa: BLE001
        log.exception("Weather fetch failed: %s", exc)
        out["summary"] = f"Weather lookup failed: {exc}"
        out["error"] = str(exc)
        return out
