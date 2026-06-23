"""Durable orchestrator — THE HERO.

A single Lambda using the AWS Durable Execution SDK. The runtime checkpoints
every context.step() and context.parallel() — the workflow survives timeouts,
cold starts, and crashes without a state machine file.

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
from botocore.config import Config as BotocoreConfig
from aws_durable_execution_sdk_python import (
    DurableContext,
    durable_execution,
    durable_step,
    StepContext,
)
from aws_durable_execution_sdk_python.config import Duration, ParallelConfig, StepConfig, StepSemantics, WaitForCallbackConfig
from aws_durable_execution_sdk_python.exceptions import CallbackError
from aws_durable_execution_sdk_python.retries import RetryStrategyConfig, create_retry_strategy, JitterStrategy
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest
import botocore.session as botocore_session

logging.basicConfig()
log = logging.getLogger()
log.setLevel(os.environ.get("LOG_LEVEL", "INFO"))

RESULTS_TABLE   = os.environ["RESULTS_TABLE_NAME"]
APPSYNC_HOST    = os.environ["APPSYNC_HTTP_ENDPOINT"]   # e.g. abc123.appsync-api.us-west-2.amazonaws.com
APPSYNC_URL     = f"https://{APPSYNC_HOST}/event"
AWS_REGION      = os.environ.get("AWS_REGION", "us-west-2")

ddb    = boto3.resource("dynamodb")
table  = ddb.Table(RESULTS_TABLE)
# read_timeout must exceed the longest Lambda timeout (Logistics/Communications = 120s,
# Planner = 180s). Set to 200s so no agent invocation is dropped by the client.
_lam   = boto3.client("lambda", config=BotocoreConfig(read_timeout=200))

# Botocore session cached at module level — credentials fetched once per container.
_botocore_session = botocore_session.Session()

# Retry strategy for durable steps — exponential backoff with full jitter.
# Covers transient Lambda throttles and network blips.
_STEP_RETRY = create_retry_strategy(RetryStrategyConfig(
    max_attempts=3,
    initial_delay=Duration.from_seconds(2),
    max_delay=Duration.from_seconds(30),
    backoff_rate=2.0,
    jitter_strategy=JitterStrategy.FULL,
))
_STEP_CONFIG = StepConfig(retry_strategy=_STEP_RETRY)

# LLM steps are non-idempotent — a checkpoint crash between LLM response and
# checkpoint write would re-invoke Bedrock and bill twice. AT_MOST_ONCE_PER_RETRY
# skips re-execution within the same retry attempt if the step already ran.
_LLM_STEP_CONFIG = StepConfig(
    retry_strategy=_STEP_RETRY,
    step_semantics=StepSemantics.AT_MOST_ONCE_PER_RETRY,
)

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
# Durable steps — each is checkpointed by the SDK
# ---------------------------------------------------------------------------
def _invoke(fn_arn: str, payload: dict) -> dict:
    resp = _lam.invoke(
        FunctionName=fn_arn,
        InvocationType="RequestResponse",
        Payload=json.dumps(payload).encode(),
    )
    body = resp["Payload"].read()
    result = json.loads(body)
    if resp.get("FunctionError"):
        raise RuntimeError(f"Lambda {fn_arn} failed: {result}")
    return result


@durable_step
def step_triage(step_ctx: StepContext, fn_arn: str, incident_id: str, report: str) -> dict:
    return _invoke(fn_arn, {"incidentId": incident_id, "report": report})


@durable_step
def step_geocode(step_ctx: StepContext, fn_arn: str, location: str) -> dict:
    return _invoke(fn_arn, {"location": location})


@durable_step
def step_weather(step_ctx: StepContext, fn_arn: str, state_code: str, county: str) -> dict:
    return _invoke(fn_arn, {"stateCode": state_code, "area": county})


@durable_step
def step_population(step_ctx: StepContext, fn_arn: str, geo: dict, triage: dict) -> dict:
    return _invoke(fn_arn, {
        "stateFips":    geo.get("stateFips"),
        "countyFips":   geo.get("countyFips"),
        "placeFips":    geo.get("placeFips"),
        "place":        geo.get("place"),
        "disasterType": triage.get("disasterType"),
        "severity":     triage.get("severity"),
    })


@durable_step
def step_history(step_ctx: StepContext, fn_arn: str, triage: dict, geo: dict) -> dict:
    return _invoke(fn_arn, {
        "disasterType": triage.get("disasterType"),
        "stateCode":    geo.get("stateCode"),
        "county":       geo.get("county"),
        "place":        geo.get("place"),
    })


@durable_step
def step_resources(step_ctx: StepContext, fn_arn: str, triage: dict, population: dict) -> dict:
    return _invoke(fn_arn, {
        "disasterType":      triage.get("disasterType"),
        "affectedPopulation": population.get("affectedPopulation"),
        "severity":          triage.get("severity"),
    })


@durable_step
def step_damage(step_ctx: StepContext, fn_arn: str, triage: dict, geo: dict, population: dict) -> dict:
    return _invoke(fn_arn, {"triage": triage, "geo": geo, "population": population})


@durable_step
def step_plan(step_ctx: StepContext, fn_arn: str, report: str, triage: dict,
              geo: dict, weather: dict, population: dict, history: dict,
              resources: dict, damage: dict) -> dict:
    return _invoke(fn_arn, {
        "report": report, "triage": triage, "geo": geo,
        "weather": weather, "population": population,
        "history": history, "resources": resources, "damage": damage,
    })


@durable_step
def step_logistics(step_ctx: StepContext, fn_arn: str, triage: dict, geo: dict,
                   population: dict, resources: dict, plan: dict) -> dict:
    return _invoke(fn_arn, {
        "triage": triage, "geo": geo, "population": population,
        "resources": resources, "plan": plan,
    })


@durable_step
def step_communications(step_ctx: StepContext, fn_arn: str, triage: dict, geo: dict,
                        population: dict, plan: dict) -> dict:
    return _invoke(fn_arn, {
        "triage": triage, "geo": geo, "population": population, "plan": plan,
    })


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
        triage = context.step(step_triage(arns["triage"], incident_id, report), config=_LLM_STEP_CONFIG)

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
                    triage2 = context.step(step_triage(arns["triage"], incident_id, augmented_report), config=_LLM_STEP_CONFIG)
                    triage["severity"] = triage2.get("severity", "moderate")
                triage["clarificationAnswers"] = answers
                triage["clarificationNeeded"] = False
            except CallbackError:
                log.warning("Clarification timed out for %s; proceeding with best-effort triage.", incident_id)
                context.step(step_push(incident_id, "clarify-timeout"), config=_STEP_CONFIG)

        context.step(step_push(incident_id, "geocode", triage=triage), config=_STEP_CONFIG)

        # Step 2: Geocode
        geo = context.step(step_geocode(arns["geocode"], triage["location"]), config=_STEP_CONFIG)
        if not geo.get("stateCode") and triage.get("stateCode"):
            geo["stateCode"] = triage["stateCode"]
            geo["stateCodeSource"] = "triage-fallback"

        context.step(step_push(incident_id, "intel", triage=triage, geo=geo), config=_STEP_CONFIG)

        # Step 3: Parallel intel gather
        def fetch_weather(ctx: DurableContext):
            return ctx.step(step_weather(arns["weather"], geo.get("stateCode", ""), geo.get("county", "")), config=_STEP_CONFIG)

        def fetch_population(ctx: DurableContext):
            return ctx.step(step_population(arns["population"], geo, triage), config=_STEP_CONFIG)

        def fetch_history(ctx: DurableContext):
            return ctx.step(step_history(arns["history"], triage, geo), config=_LLM_STEP_CONFIG)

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
            return ctx.step(step_resources(arns["resources"], triage, population), config=_STEP_CONFIG)

        def fetch_damage(ctx: DurableContext):
            return ctx.step(step_damage(arns["damage"], triage, geo, population), config=_LLM_STEP_CONFIG)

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

        # Step 5: Plan (now has damage estimate as input)
        plan = context.step(step_plan(
            arns["planner"], report, triage, geo, weather, population, history, resources, damage
        ), config=_LLM_STEP_CONFIG)

        context.step(step_push(incident_id, "finalizing",
                               triage=triage, geo=geo,
                               weather=weather, population=population, history=history,
                               resources=resources, damage=damage, plan=plan),
                     config=_STEP_CONFIG)

        # Step 6: Logistics + Communications in parallel
        def fetch_logistics(ctx: DurableContext):
            return ctx.step(step_logistics(arns["logistics"], triage, geo, population, resources, plan),
                            config=_LLM_STEP_CONFIG)

        def fetch_communications(ctx: DurableContext):
            return ctx.step(step_communications(arns["communications"], triage, geo, population, plan),
                            config=_LLM_STEP_CONFIG)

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
