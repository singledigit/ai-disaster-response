"""Durable orchestrator — THE HERO.

A single Lambda using the AWS Durable Execution SDK. The runtime checkpoints
every context.invoke(), context.step(), and context.parallel() — the workflow
survives timeouts, cold starts, and crashes without a state machine file.

Real-time progress is pushed to the browser via AppSync Events (IAM-signed
HTTP POST to the Events endpoint). No polling. No status Lambda.
The full result is written to DynamoDB once at the end for historical record.
"""
import json
import logging
import os
import time
import urllib.request

import boto3
from aws_durable_execution_sdk_python import (
    DurableContext,
    durable_execution,
    durable_step,
    StepContext,
)
from aws_durable_execution_sdk_python.config import (
    Duration,
    InvokeConfig,
    ParallelConfig,
    StepConfig,
    WaitForCallbackConfig,
)
from aws_durable_execution_sdk_python.exceptions import CallbackError
from aws_durable_execution_sdk_python.retries import RetryStrategyConfig, create_retry_strategy, JitterStrategy
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest
import botocore.session as botocore_session

logging.basicConfig()
log = logging.getLogger()
log.setLevel(os.environ.get("LOG_LEVEL", "INFO"))

RESULTS_TABLE   = os.environ["RESULTS_TABLE_NAME"]
APPSYNC_HOST    = os.environ["APPSYNC_HTTP_ENDPOINT"]
APPSYNC_URL     = f"https://{APPSYNC_HOST}/event"
AWS_REGION      = os.environ.get("AWS_REGION", "us-west-2")

ddb   = boto3.resource("dynamodb")
table = ddb.Table(RESULTS_TABLE)

# Botocore session cached at module level — credentials fetched once per container.
_botocore_session = botocore_session.Session()

# Retry strategy for durable steps — exponential backoff with full jitter.
_STEP_RETRY = create_retry_strategy(RetryStrategyConfig(
    max_attempts=3,
    initial_delay=Duration.from_seconds(2),
    max_delay=Duration.from_seconds(30),
    backoff_rate=2.0,
    jitter_strategy=JitterStrategy.FULL,
))
_STEP_CONFIG = StepConfig(retry_strategy=_STEP_RETRY)

# Invoke config for tool Lambdas — deterministic, generous timeout.
_TOOL_INVOKE_CONFIG = InvokeConfig(timeout=Duration.from_seconds(120))

# Invoke config for agent Lambdas — LLM calls, longer timeout.
_AGENT_INVOKE_CONFIG = InvokeConfig(timeout=Duration.from_seconds(300))


# ---------------------------------------------------------------------------
# AppSync Events publish helper (IAM SigV4)
# ---------------------------------------------------------------------------
def _appsync_publish(channel: str, event: dict) -> None:
    """Fire-and-forget publish to AppSync Events via SigV4-signed HTTP POST."""
    body = json.dumps({
        "channel": channel,
        "events": [json.dumps(event, default=str)],
    }).encode()

    request = AWSRequest(
        method="POST",
        url=APPSYNC_URL,
        data=body,
        headers={
            "Content-Type": "application/json",
            "host": APPSYNC_HOST,
        },
    )

    creds = _botocore_session.get_credentials().get_frozen_credentials()
    SigV4Auth(creds, "appsync", AWS_REGION).add_auth(request)

    prepared = request.prepare()
    req = urllib.request.Request(
        prepared.url,
        data=body,
        headers=dict(prepared.headers),
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            log.debug("AppSync publish %s → %s", channel, resp.status)
    except Exception as exc:  # noqa: BLE001 — progress push must not crash workflow
        log.warning("AppSync publish failed (non-fatal): %s", exc)


def _push(incident_id: str, phase: str, status: str = "RUNNING", **fields) -> None:
    """Push a phase update to the browser via AppSync and log it."""
    event = {"incidentId": incident_id, "phase": phase, "status": status}
    event.update(fields)
    _appsync_publish(f"incidents/{incident_id}", event)
    log.info("Phase: %s status: %s", phase, status)


# ---------------------------------------------------------------------------
# DynamoDB — write once at end for historical record
# ---------------------------------------------------------------------------
def _save_result(incident_id: str, report: str, status: str,
                 triage=None, geo=None, weather=None, population=None,
                 history=None, resources=None, damage=None, plan=None,
                 logistics=None, communications=None, error_info=None) -> None:
    now = int(time.time())
    item = {
        "incidentId": incident_id,
        "report": report,
        "status": status,
        "createdAt": now,
        "ttl": now + 90 * 24 * 3600,  # 90 days
    }
    for key, val in [("triage", triage), ("geo", geo), ("weather", weather),
                     ("population", population), ("history", history),
                     ("resources", resources), ("damage", damage), ("plan", plan),
                     ("logistics", logistics), ("communications", communications),
                     ("errorInfo", error_info)]:
        if val is not None:
            item[key] = json.dumps(val, default=str) if isinstance(val, dict) else val
    table.put_item(Item=item)
    log.info("Saved result for %s → %s", incident_id, status)


# ---------------------------------------------------------------------------
# Durable step — AppSync publish with deterministic idempotency key
# ---------------------------------------------------------------------------
@durable_step
def step_push(step_ctx: StepContext, incident_id: str, phase: str,
              status: str = "RUNNING", **fields) -> None:
    """AppSync publish inside a step with a deterministic idempotency key.

    The key is derived from incident_id + phase so it is stable across replays.
    The frontend discards any message whose eventId it has already processed.
    """
    fields["eventId"] = f"{incident_id}:{phase}"
    _push(incident_id, phase, status, **fields)


@durable_step
def step_save(step_ctx: StepContext, incident_id: str, report: str, status: str,
              triage=None, geo=None, weather=None, population=None,
              history=None, resources=None, damage=None, plan=None,
              logistics=None, communications=None, error_info=None) -> None:
    """DynamoDB write inside a step — exactly-once, timestamp captured once."""
    _save_result(incident_id, report, status,
                 triage=triage, geo=geo, weather=weather, population=population,
                 history=history, resources=resources, damage=damage, plan=plan,
                 logistics=logistics, communications=communications, error_info=error_info)


# ---------------------------------------------------------------------------
# Durable handler
# ---------------------------------------------------------------------------
@durable_execution
def handler(event: dict, context: DurableContext) -> dict:
    incident_id = event["incidentId"]
    report      = event["report"]

    arns = {
        "triage":         os.environ["TRIAGE_AGENT_ARN"],
        "geocode":        os.environ["GEOCODE_TOOL_ARN"],
        "weather":        os.environ["WEATHER_TOOL_ARN"],
        "population":     os.environ["POPULATION_TOOL_ARN"],
        "history":        os.environ["HISTORY_AGENT_ARN"],
        "resources":      os.environ["RESOURCES_TOOL_ARN"],
        "damage":         os.environ["DAMAGE_ESTIMATOR_ARN"],
        "planner":        os.environ["PLANNER_AGENT_ARN"],
        "logistics":      os.environ["LOGISTICS_AGENT_ARN"],
        "communications": os.environ["COMMUNICATIONS_AGENT_ARN"],
    }

    try:
        # Step 1: Triage
        context.step(step_push(incident_id, "triage"), config=_STEP_CONFIG)
        triage = context.invoke(
            function_name=arns["triage"],
            payload={"incidentId": incident_id, "report": report},
            name="triage",
            config=_AGENT_INVOKE_CONFIG,
        )

        # Step 1b: Clarification (optional) — suspend and wait for user answers
        if triage.get("clarificationNeeded"):
            def _submit_clarify(callback_id: str, _ctx):
                _push(incident_id, "clarify",
                      questions=triage["clarificationQuestions"],
                      callbackId=callback_id)

            try:
                clarify_result = context.wait_for_callback(
                    submitter=_submit_clarify,
                    name="wait-for-clarification",
                    config=WaitForCallbackConfig(timeout=Duration.from_minutes(10)),
                )
                if isinstance(clarify_result, str):
                    clarify_result = json.loads(clarify_result)
                answers = clarify_result.get("answers", {})
                if answers.get("location"):
                    triage["location"] = answers["location"]
                if answers.get("disasterType"):
                    triage["disasterType"] = answers["disasterType"]
                if answers.get("severity"):
                    augmented_report = f"{report}\nAdditional context: {answers['severity']}"
                    triage2 = context.invoke(
                        function_name=arns["triage"],
                        payload={"incidentId": incident_id, "report": augmented_report},
                        name="triage-clarified",
                        config=_AGENT_INVOKE_CONFIG,
                    )
                    triage["severity"] = triage2.get("severity", "moderate")
                triage["clarificationAnswers"] = answers
                triage["clarificationNeeded"] = False
            except CallbackError:
                log.warning("Clarification timed out for %s; proceeding with best-effort triage.", incident_id)
                context.step(step_push(incident_id, "clarify-timeout"), config=_STEP_CONFIG)

        context.step(step_push(incident_id, "geocode", triage=triage), config=_STEP_CONFIG)

        # Step 2: Geocode
        geo = context.invoke(
            function_name=arns["geocode"],
            payload={"location": triage["location"]},
            name="geocode",
            config=_TOOL_INVOKE_CONFIG,
        )
        if not geo.get("stateCode") and triage.get("stateCode"):
            geo["stateCode"] = triage["stateCode"]
            geo["stateCodeSource"] = "triage-fallback"

        context.step(step_push(incident_id, "intel", triage=triage, geo=geo), config=_STEP_CONFIG)

        # Step 3: Parallel intel gather
        def fetch_weather(ctx: DurableContext):
            return ctx.invoke(
                function_name=arns["weather"],
                payload={"stateCode": geo.get("stateCode", ""), "area": geo.get("county", "")},
                name="weather",
                config=_TOOL_INVOKE_CONFIG,
            )

        def fetch_population(ctx: DurableContext):
            return ctx.invoke(
                function_name=arns["population"],
                payload={
                    "stateFips":    geo.get("stateFips"),
                    "countyFips":   geo.get("countyFips"),
                    "placeFips":    geo.get("placeFips"),
                    "place":        geo.get("place"),
                    "disasterType": triage.get("disasterType"),
                    "severity":     triage.get("severity"),
                },
                name="population",
                config=_TOOL_INVOKE_CONFIG,
            )

        def fetch_history(ctx: DurableContext):
            return ctx.invoke(
                function_name=arns["history"],
                payload={
                    "disasterType": triage.get("disasterType"),
                    "stateCode":    geo.get("stateCode"),
                    "county":       geo.get("county"),
                    "place":        geo.get("place"),
                },
                name="history",
                config=_AGENT_INVOKE_CONFIG,
            )

        intel = context.parallel(
            [fetch_weather, fetch_population, fetch_history],
            name="gather-intel",
            config=ParallelConfig(max_concurrency=3),
        )
        weather, population, history = intel.get_results()
        context.step(step_push(incident_id, "resources",
                               triage=triage, geo=geo,
                               weather=weather, population=population, history=history),
                     config=_STEP_CONFIG)

        # Step 4: Resources + Damage Estimator in parallel
        def fetch_resources(ctx: DurableContext):
            return ctx.invoke(
                function_name=arns["resources"],
                payload={
                    "disasterType":       triage.get("disasterType"),
                    "affectedPopulation": population.get("affectedPopulation"),
                    "severity":           triage.get("severity"),
                },
                name="resources",
                config=_TOOL_INVOKE_CONFIG,
            )

        def fetch_damage(ctx: DurableContext):
            return ctx.invoke(
                function_name=arns["damage"],
                payload={"triage": triage, "geo": geo, "population": population},
                name="damage",
                config=_AGENT_INVOKE_CONFIG,
            )

        resource_intel = context.parallel(
            [fetch_resources, fetch_damage],
            name="gather-resource-intel",
            config=ParallelConfig(max_concurrency=2),
        )
        resources, damage = resource_intel.get_results()

        context.step(step_push(incident_id, "planning",
                               triage=triage, geo=geo,
                               weather=weather, population=population, history=history,
                               resources=resources, damage=damage),
                     config=_STEP_CONFIG)

        # Step 5: Planner
        plan = context.invoke(
            function_name=arns["planner"],
            payload={
                "report": report, "triage": triage, "geo": geo,
                "weather": weather, "population": population,
                "history": history, "resources": resources, "damage": damage,
            },
            name="planner",
            config=_AGENT_INVOKE_CONFIG,
        )

        context.step(step_push(incident_id, "finalizing",
                               triage=triage, geo=geo,
                               weather=weather, population=population, history=history,
                               resources=resources, damage=damage, plan=plan),
                     config=_STEP_CONFIG)

        # Step 6: Logistics + Communications in parallel
        def fetch_logistics(ctx: DurableContext):
            return ctx.invoke(
                function_name=arns["logistics"],
                payload={
                    "triage": triage, "geo": geo, "population": population,
                    "resources": resources, "plan": plan,
                },
                name="logistics",
                config=_AGENT_INVOKE_CONFIG,
            )

        def fetch_communications(ctx: DurableContext):
            return ctx.invoke(
                function_name=arns["communications"],
                payload={
                    "triage": triage, "geo": geo,
                    "population": population, "plan": plan,
                },
                name="communications",
                config=_AGENT_INVOKE_CONFIG,
            )

        output_intel = context.parallel(
            [fetch_logistics, fetch_communications],
            name="generate-outputs",
            config=ParallelConfig(max_concurrency=2),
        )
        logistics, communications = output_intel.get_results()

        context.step(step_push(incident_id, "done", status="COMPLETE",
                               triage=triage, geo=geo,
                               weather=weather, population=population, history=history,
                               resources=resources, damage=damage, plan=plan,
                               logistics=logistics, communications=communications),
                     config=_STEP_CONFIG)

        context.step(step_save(incident_id, report, "COMPLETE",
                               triage=triage, geo=geo,
                               weather=weather, population=population, history=history,
                               resources=resources, damage=damage, plan=plan,
                               logistics=logistics, communications=communications),
                     config=_STEP_CONFIG)

    except Exception as exc:  # noqa: BLE001
        log.exception("Orchestration failed for %s: %s", incident_id, exc)
        context.step(step_push(incident_id, "failed", status="FAILED", errorInfo=str(exc)), config=_STEP_CONFIG)
        context.step(step_save(incident_id, report, "FAILED", error_info=str(exc)), config=_STEP_CONFIG)
        raise

    return {"incidentId": incident_id, "status": "COMPLETE"}
