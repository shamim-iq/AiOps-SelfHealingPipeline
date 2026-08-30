import importlib.util
from pathlib import Path


HANDLER_PATH = Path(__file__).resolve().parents[1] / "ops" / "lambda" / "incident_handler.py"
SPEC = importlib.util.spec_from_file_location("incident_handler", HANDLER_PATH)
incident_handler = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(incident_handler)


def test_build_incident_classifies_known_status_alarm():
    event = {
        "source": "aws.cloudwatch",
        "detail-type": "CloudWatch Alarm State Change",
        "region": "us-east-1",
        "time": "2026-08-30T11:30:00Z",
        "detail": {
            "alarmName": "shp-weather-ec2-status-check-failed",
            "previousState": {"value": "OK"},
            "state": {"value": "ALARM"},
            "configuration": {
                "metrics": [
                    {
                        "metricStat": {
                            "metric": {
                                "dimensions": {
                                    "InstanceId": "i-0fbe554d97e7d48b9"
                                }
                            }
                        }
                    }
                ]
            },
        },
    }

    incident = incident_handler.build_incident(event)

    assert incident["alarm_name"] == "shp-weather-ec2-status-check-failed"
    assert incident["category"] == "ec2_status_check"
    assert incident["severity"] == "critical"
    assert incident["instance_id"] == "i-0fbe554d97e7d48b9"
    assert incident["current_state"] == "ALARM"


def test_lambda_handler_returns_compact_response():
    incident_handler.SSM = None

    result = incident_handler.lambda_handler(
        {
            "detail": {
                "alarmName": "shp-weather-ec2-high-cpu",
                "state": {"value": "OK"},
            }
        },
        None,
    )

    assert result == {
        "handled": True,
        "alarm_name": "shp-weather-ec2-high-cpu",
        "category": "ec2_high_cpu",
        "current_state": "OK",
        "remediation": {
            "attempted": False,
            "reason": "state_is_not_alarm",
        },
    }


class FakeSsmClient:
    def __init__(self):
        self.calls = []

    def send_command(self, **kwargs):
        self.calls.append(kwargs)
        return {"Command": {"CommandId": "cmd-123"}}


def test_lambda_handler_runs_approved_high_cpu_remediation():
    fake_ssm = FakeSsmClient()
    incident_handler.SSM = fake_ssm

    result = incident_handler.lambda_handler(
        {
            "detail": {
                "alarmName": "shp-weather-ec2-high-cpu",
                "state": {"value": "ALARM"},
                "configuration": {
                    "metrics": [
                        {
                            "metricStat": {
                                "metric": {
                                    "dimensions": {
                                        "InstanceId": "i-0fbe554d97e7d48b9"
                                    }
                                }
                            }
                        }
                    ]
                },
            }
        },
        None,
    )

    assert result["remediation"] == {
        "attempted": True,
        "action": "restart_weather_container",
        "command_id": "cmd-123",
        "document": "AWS-RunShellScript",
    }
    assert fake_ssm.calls[0]["InstanceIds"] == ["i-0fbe554d97e7d48b9"]
    assert fake_ssm.calls[0]["DocumentName"] == "AWS-RunShellScript"
    assert fake_ssm.calls[0]["Parameters"]["commands"] == [
        "date -u",
        "docker ps --filter name=self-healing-weather --format '{{.Names}} {{.Status}}'",
        "docker restart self-healing-weather",
        "sleep 5",
        "docker ps --filter name=self-healing-weather --format 'table {{.Names}}\\t{{.Status}}\\t{{.Ports}}'",
        "for i in 1 2 3 4 5; do curl -fsS http://127.0.0.1/health && exit 0; sleep 3; done; exit 1",
    ]
