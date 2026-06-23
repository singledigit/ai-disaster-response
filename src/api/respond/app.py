"""Respond Lambda — POST /incidents/{incidentId}/respond

Receives user answers to triage clarification questions and sends them
back to the suspended durable orchestrator via callback.
"""
import json
import logging
import os

import boto3

logging.basicConfig()
log = logging.getLogger()
log.setLevel(os.environ.get("LOG_LEVEL", "INFO"))

_lambda = boto3.client("lambda")


def handler(event, _context):
    incident_id = (event.get("pathParameters") or {}).get("incidentId", "")
    try:
        body = json.loads(event.get("body") or "{}")
    except json.JSONDecodeError:
        return _resp(400, {"error": "Invalid JSON body"})

    callback_id = body.get("callbackId")
    answers     = body.get("answers")  # dict of {id: value}

    if not callback_id:
        return _resp(400, {"error": "callbackId required"})
    if not isinstance(answers, dict):
        return _resp(400, {"error": "answers must be an object"})

    log.info("Resuming incident %s with callback %s: %s", incident_id, callback_id, answers)

    _lambda.send_durable_execution_callback_success(
        CallbackId=callback_id,
        Result=json.dumps({"incidentId": incident_id, "answers": answers}),
    )

    return _resp(200, {"status": "resumed"})


def _resp(status, body):
    return {
        "statusCode": status,
        "headers": {
            "Content-Type":                "application/json",
            "Access-Control-Allow-Origin": "*",
        },
        "body": json.dumps(body),
    }
