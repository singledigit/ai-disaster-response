"""Intake API. POST /incidents

Creates an incident record and starts the durable Lambda orchestration.
Returns the incidentId for the client to poll.

The orchestrator is invoked asynchronously (Event invocation type) with a
durable-execution-name so the same incidentId is idempotent — re-submitting
the same report returns/resumes the existing execution.
"""
import json
import logging
import os
import time
import uuid

import boto3

logging.basicConfig()
log = logging.getLogger()
log.setLevel(os.environ.get("LOG_LEVEL", "INFO"))

TABLE = os.environ["RESULTS_TABLE_NAME"]
# Alias ARN of the durable orchestrator — qualified ARN required for durable invocation.
ORCHESTRATOR_ARN = os.environ["ORCHESTRATOR_ARN"]

ddb = boto3.resource("dynamodb")
table = ddb.Table(TABLE)
lam = boto3.client("lambda")

CORS = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Headers": "Content-Type",
    "Access-Control-Allow-Methods": "POST,OPTIONS",
    "Content-Type": "application/json",
}


def _resp(code, body):
    return {"statusCode": code, "headers": CORS, "body": json.dumps(body, default=str)}


def handler(event, _context):
    try:
        body = json.loads(event.get("body") or "{}")
    except Exception:  # noqa: BLE001
        return _resp(400, {"error": "Invalid JSON body"})

    report = (body.get("report") or "").strip()
    if not report:
        return _resp(400, {"error": "Field 'report' is required."})

    incident_id = str(uuid.uuid4())
    now = int(time.time())
    table.put_item(Item={
        "incidentId": incident_id,
        "report": report,
        "status": "PENDING",
        "phase": "queued",
        "createdAt": now,
        "ttl": now + 7 * 24 * 3600,
    })

    # Async durable invocation — returns immediately, orchestrator checkpoints itself.
    # durable-execution-name ties the execution to this incidentId (idempotent).
    lam.invoke(
        FunctionName=ORCHESTRATOR_ARN,
        InvocationType="Event",
        Payload=json.dumps({"incidentId": incident_id, "report": report}).encode(),
        **{"DurableExecutionName": f"incident-{incident_id}"}
    )

    log.info("Started durable execution for incident %s", incident_id)
    return _resp(202, {"incidentId": incident_id, "status": "PENDING"})
