"""Status API. GET /incidents/{incidentId}

Returns the current incident record so the front end can render the live
orchestration timeline and the final action plan. Stringified JSON columns
written by the state machine are parsed back into objects for the client.
"""
import json
import logging
import os

import boto3

logging.basicConfig()
log = logging.getLogger()
log.setLevel(os.environ.get("LOG_LEVEL", "INFO"))

TABLE = os.environ["RESULTS_TABLE_NAME"]
ddb = boto3.resource("dynamodb")
table = ddb.Table(TABLE)

CORS = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Headers": "Content-Type",
    "Access-Control-Allow-Methods": "GET,OPTIONS",
    "Content-Type": "application/json",
}

# Columns the state machine stores as JSON strings.
JSON_FIELDS = ["triage", "geo", "weather", "population", "history", "resources", "plan"]


def _resp(code, body):
    return {"statusCode": code, "headers": CORS, "body": json.dumps(body, default=str)}


def _maybe_parse(value):
    if isinstance(value, str):
        try:
            return json.loads(value)
        except Exception:  # noqa: BLE001
            return value
    return value


def handler(event, _context):
    incident_id = (event.get("pathParameters") or {}).get("incidentId")
    if not incident_id:
        return _resp(400, {"error": "incidentId required"})

    item = table.get_item(Key={"incidentId": incident_id}).get("Item")
    if not item:
        return _resp(404, {"error": "Incident not found"})

    for field in JSON_FIELDS:
        if field in item:
            item[field] = _maybe_parse(item[field])

    return _resp(200, item)
