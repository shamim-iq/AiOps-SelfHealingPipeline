import json
import logging
from typing import Any

LOGGER = logging.getLogger()
LOGGER.setLevel(logging.INFO)
SSM = None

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
    configuration = detail.get("configuration")
    if not isinstance(configuration, dict):
        return "unknown"

    metrics = configuration.get("metrics")
    if not isinstance(metrics, list):
        return "unknown"

    for metric in metrics:
        if not isinstance(metric, dict):
            continue

        metric_stat = metric.get("metricStat")
        if not isinstance(metric_stat, dict):
            continue

        metric_data = metric_stat.get("metric")
        if not isinstance(metric_data, dict):
            continue

        dimensions = metric_data.get("dimensions")
        if not isinstance(dimensions, dict):
            continue

        instance_id = dimensions.get("InstanceId")
        if isinstance(instance_id, str):
            return instance_id

    return "unknown"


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

    incident["remediation"] = remediation_result
    LOGGER.info("weather_incident=%s", json.dumps(incident, sort_keys=True))

    return {
        "handled": True,
        "alarm_name": incident["alarm_name"],
        "category": incident["category"],
        "current_state": incident["current_state"],
        "remediation": remediation_result,
    }
