import json
import logging
import os
from pathlib import Path
from typing import Any

LOGGER = logging.getLogger()
LOGGER.setLevel(logging.INFO)
SSM = None
BEDROCK = None
CACHE = None
CACHE_PATH = Path(__file__).resolve().parents[1] / "diagnosis-cache.json"
CACHE_PATHS = [
    Path(__file__).resolve().parent / "diagnosis-cache.json",
    CACHE_PATH,
]
DEFAULT_BEDROCK_MODEL_ID = "us.amazon.nova-micro-v1:0"

KNOWN_ALARMS = {
    "shp-weather-ec2-status-check-failed": {
        "severity": "critical",
        "category": "ec2_status_check",
        "summary": "EC2 status check alarm changed state.",
    },
    "shp-weather-ec2-high-cpu": {
        "severity": "warning",
        "category": "ec2_high_cpu",
        "summary": "EC2 high CPU alarm changed state.",
    },
}

APPROVED_REMEDIATIONS = {
    "ec2_high_cpu": {
        "action": "restart_weather_container",
        "document": "AWS-RunShellScript",
        "commands": [
            "date -u",
            "docker ps --filter name=self-healing-weather --format '{{.Names}} {{.Status}}'",
            "docker restart self-healing-weather",
            "sleep 5",
            "docker ps --filter name=self-healing-weather --format 'table {{.Names}}\\t{{.Status}}\\t{{.Ports}}'",
            "for i in 1 2 3 4 5; do curl -fsS http://127.0.0.1/health && exit 0; sleep 3; done; exit 1",
        ],
    },
}


def _get_detail(event: dict[str, Any]) -> dict[str, Any]:
    detail = event.get("detail")
    return detail if isinstance(detail, dict) else {}


def _get_alarm_name(detail: dict[str, Any]) -> str:
    alarm_name = detail.get("alarmName")
    return alarm_name if isinstance(alarm_name, str) else "unknown"


def _get_state_value(detail: dict[str, Any], key: str) -> str:
    state = detail.get(key)
    if not isinstance(state, dict):
        return "unknown"

    value = state.get("value")
    return value if isinstance(value, str) else "unknown"


def _extract_instance_id(detail: dict[str, Any]) -> str:
    dimensions = _extract_metric_dimensions(detail)
    instance_id = dimensions.get("InstanceId")
    return instance_id if isinstance(instance_id, str) else "unknown"


def _extract_metric_data(detail: dict[str, Any]) -> dict[str, Any]:
    configuration = detail.get("configuration")
    if not isinstance(configuration, dict):
        return {}

    metrics = configuration.get("metrics")
    if not isinstance(metrics, list):
        return {}

    for metric in metrics:
        if not isinstance(metric, dict):
            continue

        metric_stat = metric.get("metricStat")
        if not isinstance(metric_stat, dict):
            continue

        metric_data = metric_stat.get("metric")
        if not isinstance(metric_data, dict):
            continue

        return metric_data

    return {}


def _extract_metric_dimensions(detail: dict[str, Any]) -> dict[str, Any]:
    metric_data = _extract_metric_data(detail)
    dimensions = metric_data.get("dimensions")
    return dimensions if isinstance(dimensions, dict) else {}


def _extract_metric_identity(detail: dict[str, Any]) -> dict[str, str]:
    metric_data = _extract_metric_data(detail)

    return {
        "namespace": str(metric_data.get("namespace", "unknown")),
        "metric_name": str(metric_data.get("name", "unknown")),
    }


def build_incident(event: dict[str, Any]) -> dict[str, Any]:
    detail = _get_detail(event)
    alarm_name = _get_alarm_name(detail)
    classification = KNOWN_ALARMS.get(
        alarm_name,
        {
            "severity": "unknown",
            "category": "unknown_alarm",
            "summary": "Unknown alarm changed state.",
        },
    )

    return {
        "source": event.get("source", "unknown"),
        "detail_type": event.get("detail-type", "unknown"),
        "region": event.get("region", "unknown"),
        "time": event.get("time", "unknown"),
        "alarm_name": alarm_name,
        "instance_id": _extract_instance_id(detail),
        "previous_state": _get_state_value(detail, "previousState"),
        "current_state": _get_state_value(detail, "state"),
        "severity": classification["severity"],
        "category": classification["category"],
        "summary": classification["summary"],
    }


def choose_remediation(incident: dict[str, Any]) -> dict[str, Any]:
    if incident["current_state"] != "ALARM":
        return {"selected": False, "reason": "state_is_not_alarm"}

    if incident["instance_id"] == "unknown":
        return {"selected": False, "reason": "missing_instance_id"}

    remediation = APPROVED_REMEDIATIONS.get(incident["category"])
    if remediation is None:
        return {"selected": False, "reason": "no_approved_remediation"}

    return {
        "selected": True,
        "reason": "approved_remediation_found",
        **remediation,
    }


def build_diagnosis_payload(event: dict[str, Any], incident: dict[str, Any]) -> dict[str, Any]:
    detail = _get_detail(event)
    metric_identity = _extract_metric_identity(detail)

    return {
        "schema": "self-healing-pipeline.diagnosis.v1",
        "source": incident["source"],
        "detail_type": incident["detail_type"],
        "region": incident["region"],
        "time": incident["time"],
        "alarm": {
            "name": incident["alarm_name"],
            "previous_state": incident["previous_state"],
            "current_state": incident["current_state"],
        },
        "resource": {
            "type": "ec2_instance" if incident["instance_id"] != "unknown" else "unknown",
            "id": incident["instance_id"],
        },
        "metric": metric_identity,
        "classification": {
            "category": incident["category"],
            "severity": incident["severity"],
            "summary": incident["summary"],
        },
        "controls": {
            "raw_logs_included": False,
            "ai_execution_allowed": False,
            "automatic_pr_allowed": False,
            "approved_remediation_only": True,
        },
    }


def build_diagnosis_fingerprint(payload: dict[str, Any]) -> str:
    classification = payload.get("classification", {})
    metric = payload.get("metric", {})
    resource = payload.get("resource", {})

    return "|".join(
        [
            str(classification.get("category", "unknown")),
            str(metric.get("namespace", "unknown")),
            str(metric.get("metric_name", "unknown")),
            str(resource.get("type", "unknown")),
        ]
    )


def load_diagnosis_cache() -> dict[str, Any]:
    global CACHE

    if CACHE is not None:
        return CACHE

    configured_path = os.environ.get("DIAGNOSIS_CACHE_PATH")
    cache_paths = [Path(configured_path)] if configured_path else CACHE_PATHS

    for cache_path in cache_paths:
        try:
            with cache_path.open(encoding="utf-8") as cache_file:
                CACHE = json.load(cache_file)
                return CACHE
        except FileNotFoundError:
            continue

    CACHE = {"version": 1, "entries": {}}

    return CACHE


def find_cached_diagnosis(payload: dict[str, Any]) -> dict[str, Any]:
    fingerprint = build_diagnosis_fingerprint(payload)
    cache = load_diagnosis_cache()
    entries = cache.get("entries", {})
    entry = entries.get(fingerprint) if isinstance(entries, dict) else None

    if not isinstance(entry, dict):
        return {
            "hit": False,
            "fingerprint": fingerprint,
        }

    return {
        "hit": True,
        "fingerprint": fingerprint,
        "entry": entry,
    }


def _bedrock_enabled() -> bool:
    return os.environ.get("BEDROCK_DIAGNOSIS_ENABLED", "false").lower() == "true"


def build_bedrock_prompt(payload: dict[str, Any]) -> str:
    return (
        "You are diagnosing a small AWS self-healing lab incident. "
        "Use only the sanitized JSON payload. Do not assume hidden logs, secrets, or commands. "
        "Return compact JSON only with keys: category, suspected_cause, confidence, "
        "recommended_next_step, pr_workflow_recommended, safety_notes. "
        "Do not include shell commands and do not recommend automatic remediation.\n\n"
        f"Sanitized incident payload:\n{json.dumps(payload, sort_keys=True)}"
    )


def _parse_bedrock_text(response: dict[str, Any]) -> str:
    output = response.get("output", {})
    message = output.get("message", {}) if isinstance(output, dict) else {}
    content = message.get("content", []) if isinstance(message, dict) else []

    if not isinstance(content, list):
        return ""

    text_parts = []
    for part in content:
        if isinstance(part, dict) and isinstance(part.get("text"), str):
            text_parts.append(part["text"])

    return "".join(text_parts).strip()


def _parse_invoke_model_text(response: dict[str, Any]) -> str:
    body = response.get("body")
    if hasattr(body, "read"):
        body = body.read()

    if isinstance(body, bytes):
        body = body.decode("utf-8")

    parsed_body = json.loads(body) if isinstance(body, str) else body
    content = []
    if isinstance(parsed_body, dict):
        output = parsed_body.get("output", {})
        message = output.get("message", {}) if isinstance(output, dict) else {}
        content = message.get("content", []) if isinstance(message, dict) else []
        if not content:
            content = parsed_body.get("content", [])

    if not isinstance(content, list):
        return ""

    text_parts = []
    for part in content:
        if isinstance(part, dict) and isinstance(part.get("text"), str):
            text_parts.append(part["text"])

    return "".join(text_parts).strip()


def _invoke_bedrock_model(bedrock: Any, model_id: str, prompt: str) -> dict[str, Any]:
    if model_id.startswith("amazon.nova-") or model_id.startswith("us.amazon.nova-"):
        body = {
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {
                            "text": prompt,
                        }
                    ],
                }
            ],
            "inferenceConfig": {
                "maxTokens": 500,
                "temperature": 0,
            },
        }
    else:
        body = {
            "anthropic_version": "bedrock-2023-05-31",
            "max_tokens": 500,
            "temperature": 0,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": prompt,
                        }
                    ],
                }
            ],
        }

    response = bedrock.invoke_model(
        modelId=model_id,
        body=json.dumps(body),
    )
    text = _parse_invoke_model_text(response)
    return json.loads(text)


def request_bedrock_diagnosis(payload: dict[str, Any]) -> dict[str, Any]:
    if not _bedrock_enabled():
        return {
            "attempted": False,
            "reason": "bedrock_disabled",
        }

    model_id = os.environ.get("BEDROCK_MODEL_ID", DEFAULT_BEDROCK_MODEL_ID)
    bedrock = BEDROCK
    if bedrock is None:
        import boto3

        bedrock = boto3.client("bedrock-runtime")

    prompt = build_bedrock_prompt(payload)
    try:
        response = bedrock.converse(
            modelId=model_id,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "text": prompt,
                        }
                    ],
                }
            ],
            inferenceConfig={
                "maxTokens": 500,
                "temperature": 0,
            },
        )
        text = _parse_bedrock_text(response)
        parsed = json.loads(text)
        api = "converse"
    except Exception as converse_exc:
        if "Operation not allowed" not in str(converse_exc):
            return {
                "attempted": True,
                "model_id": model_id,
                "status": "error",
                "error_type": converse_exc.__class__.__name__,
                "error": str(converse_exc),
            }

        try:
            parsed = _invoke_bedrock_model(bedrock, model_id, prompt)
            api = "invoke_model"
        except Exception as invoke_exc:
            return {
                "attempted": True,
                "model_id": model_id,
                "status": "error",
                "error_type": invoke_exc.__class__.__name__,
                "error": str(invoke_exc),
                "fallback_from": "converse",
                "fallback_reason": str(converse_exc),
            }

    return {
        "attempted": True,
        "model_id": model_id,
        "api": api,
        "status": "success",
        "result": parsed,
    }


def choose_diagnosis(event: dict[str, Any], incident: dict[str, Any]) -> dict[str, Any]:
    if incident["category"] != "unknown_alarm":
        return {"eligible": False, "reason": "known_alarm"}

    if incident["current_state"] != "ALARM":
        return {"eligible": False, "reason": "state_is_not_alarm"}

    payload = build_diagnosis_payload(event, incident)
    cached = find_cached_diagnosis(payload)
    if cached["hit"]:
        return {
            "eligible": False,
            "reason": "cache_hit",
            "cache": cached,
            "payload": payload,
        }

    ai_diagnosis = request_bedrock_diagnosis(payload)
    if ai_diagnosis["attempted"] and ai_diagnosis.get("status") == "success":
        return {
            "eligible": False,
            "reason": "bedrock_diagnosis_generated",
            "human_review_required": True,
            "cache": cached,
            "ai_diagnosis": ai_diagnosis,
            "payload": payload,
        }

    return {
        "eligible": True,
        "reason": "cache_miss_requires_human_review",
        "human_review_required": True,
        "next_step": "review_sanitized_payload_before_ai_or_pr_workflow",
        "cache": cached,
        "ai_diagnosis": ai_diagnosis,
        "payload": payload,
    }


def run_remediation(incident: dict[str, Any], remediation: dict[str, Any]) -> dict[str, Any]:
    if not remediation["selected"]:
        return {
            "attempted": False,
            "reason": remediation["reason"],
        }

    ssm = SSM
    if ssm is None:
        import boto3

        ssm = boto3.client("ssm")

    response = ssm.send_command(
        InstanceIds=[incident["instance_id"]],
        DocumentName=remediation["document"],
        Parameters={"commands": remediation["commands"]},
        Comment=f"SelfHealingPipeline {remediation['action']} for {incident['alarm_name']}",
        CloudWatchOutputConfig={
            "CloudWatchOutputEnabled": False,
        },
    )

    return {
        "attempted": True,
        "action": remediation["action"],
        "command_id": response["Command"]["CommandId"],
        "document": remediation["document"],
    }


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    incident = build_incident(event)
    remediation = choose_remediation(incident)
    remediation_result = run_remediation(incident, remediation)
    diagnosis = choose_diagnosis(event, incident)

    incident["remediation"] = remediation_result
    incident["diagnosis"] = diagnosis
    LOGGER.info("weather_incident=%s", json.dumps(incident, sort_keys=True))

    return {
        "handled": True,
        "alarm_name": incident["alarm_name"],
        "category": incident["category"],
        "current_state": incident["current_state"],
        "remediation": remediation_result,
        "diagnosis": diagnosis,
    }
