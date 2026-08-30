import importlib.util
import os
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
    incident_handler.BEDROCK = None
    incident_handler.CACHE = None
    os.environ.pop("BEDROCK_DIAGNOSIS_ENABLED", None)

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
        "diagnosis": {
            "eligible": False,
            "reason": "known_alarm",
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
    incident_handler.BEDROCK = None
    incident_handler.CACHE = None
    os.environ.pop("BEDROCK_DIAGNOSIS_ENABLED", None)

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
    assert result["diagnosis"] == {
        "eligible": False,
        "reason": "known_alarm",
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


def test_lambda_handler_builds_sanitized_unknown_diagnosis_payload_on_cache_miss():
    incident_handler.SSM = None
    incident_handler.BEDROCK = None
    incident_handler.CACHE = {"version": 1, "entries": {}}
    os.environ.pop("BEDROCK_DIAGNOSIS_ENABLED", None)

    result = incident_handler.lambda_handler(
        {
            "source": "aws.cloudwatch",
            "detail-type": "CloudWatch Alarm State Change",
            "region": "us-east-1",
            "time": "2026-08-30T13:05:00Z",
            "detail": {
                "alarmName": "shp-weather-unclassified-latency",
                "previousState": {"value": "OK"},
                "state": {"value": "ALARM"},
                "configuration": {
                    "metrics": [
                        {
                            "metricStat": {
                                "metric": {
                                    "namespace": "SelfHealingPipeline/App",
                                    "name": "LatencyP95",
                                    "dimensions": {
                                        "InstanceId": "i-0fbe554d97e7d48b9",
                                        "Service": "weather",
                                    },
                                }
                            }
                        }
                    ]
                },
            },
        },
        None,
    )

    assert result["remediation"] == {
        "attempted": False,
        "reason": "no_approved_remediation",
    }
    assert result["diagnosis"]["eligible"] is True
    assert result["diagnosis"]["reason"] == "cache_miss_requires_human_review"
    assert result["diagnosis"]["cache"] == {
        "hit": False,
        "fingerprint": "unknown_alarm|SelfHealingPipeline/App|LatencyP95|ec2_instance",
    }
    assert result["diagnosis"]["ai_diagnosis"] == {
        "attempted": False,
        "reason": "bedrock_disabled",
    }

    payload = result["diagnosis"]["payload"]
    assert payload["schema"] == "self-healing-pipeline.diagnosis.v1"
    assert payload["alarm"] == {
        "name": "shp-weather-unclassified-latency",
        "previous_state": "OK",
        "current_state": "ALARM",
    }
    assert payload["resource"] == {
        "type": "ec2_instance",
        "id": "i-0fbe554d97e7d48b9",
    }
    assert payload["metric"] == {
        "namespace": "SelfHealingPipeline/App",
        "metric_name": "LatencyP95",
    }
    assert payload["controls"] == {
        "raw_logs_included": False,
        "ai_execution_allowed": False,
        "automatic_pr_allowed": False,
        "approved_remediation_only": True,
    }


def test_lambda_handler_returns_cached_diagnosis_for_known_unknown_pattern():
    incident_handler.SSM = None
    incident_handler.BEDROCK = None
    incident_handler.CACHE = None
    os.environ.pop("BEDROCK_DIAGNOSIS_ENABLED", None)

    result = incident_handler.lambda_handler(
        {
            "source": "aws.cloudwatch",
            "detail-type": "CloudWatch Alarm State Change",
            "region": "us-east-1",
            "time": "2026-08-30T13:05:00Z",
            "detail": {
                "alarmName": "shp-weather-unclassified-latency",
                "previousState": {"value": "OK"},
                "state": {"value": "ALARM"},
                "configuration": {
                    "metrics": [
                        {
                            "metricStat": {
                                "metric": {
                                    "namespace": "SelfHealingPipeline/App",
                                    "name": "LatencyP95",
                                    "dimensions": {
                                        "InstanceId": "i-0fbe554d97e7d48b9",
                                        "Service": "weather",
                                    },
                                }
                            }
                        }
                    ]
                },
            },
        },
        None,
    )

    assert result["diagnosis"]["eligible"] is False
    assert result["diagnosis"]["reason"] == "cache_hit"
    assert result["diagnosis"]["cache"]["hit"] is True
    assert result["diagnosis"]["cache"]["fingerprint"] == (
        "unknown_alarm|SelfHealingPipeline/App|LatencyP95|ec2_instance"
    )
    assert result["diagnosis"]["cache"]["entry"]["category"] == "app_latency"
    assert result["diagnosis"]["cache"]["entry"]["ai_required"] is False


class FakeBedrockClient:
    def __init__(self):
        self.calls = []

    def converse(self, **kwargs):
        self.calls.append(kwargs)
        return {
            "output": {
                "message": {
                    "content": [
                        {
                            "text": (
                                '{"category":"app_error_rate",'
                                '"suspected_cause":"The app is returning more failed responses than expected.",'
                                '"confidence":"medium",'
                                '"recommended_next_step":"Review recent route changes and application error logs.",'
                                '"pr_workflow_recommended":true,'
                                '"safety_notes":"Human review is required before any change or deployment."}'
                            )
                        }
                    ]
                }
            }
        }


class FakeBedrockInvokeFallbackClient:
    def __init__(self):
        self.converse_calls = []
        self.invoke_model_calls = []

    def converse(self, **kwargs):
        self.converse_calls.append(kwargs)
        raise ValueError("An error occurred (ValidationException) when calling the Converse operation: Operation not allowed")

    def invoke_model(self, **kwargs):
        self.invoke_model_calls.append(kwargs)

        class Body:
            def read(self):
                return (
                    b'{"content":[{"text":"{\\"category\\":\\"app_error_rate\\",'
                    b'\\"suspected_cause\\":\\"The app is returning more failed responses than expected.\\",'
                    b'\\"confidence\\":\\"medium\\",'
                    b'\\"recommended_next_step\\":\\"Review recent route changes and application error logs.\\",'
                    b'\\"pr_workflow_recommended\\":true,'
                    b'\\"safety_notes\\":\\"Human review is required before any change or deployment.\\"}"}]}'
                )

        return {"body": Body()}


class FakeNovaBedrockClient:
    def __init__(self):
        self.calls = []

    def converse(self, **kwargs):
        self.calls.append(("converse", kwargs))
        raise ValueError("An error occurred (ValidationException) when calling the Converse operation: Operation not allowed")

    def invoke_model(self, **kwargs):
        self.calls.append(("invoke_model", kwargs))

        class Body:
            def read(self):
                return (
                    b'{"output":{"message":{"content":[{"text":"{\\"category\\":\\"app_error_rate\\",'
                    b'\\"suspected_cause\\":\\"The app is returning more failed responses than expected.\\",'
                    b'\\"confidence\\":\\"medium\\",'
                    b'\\"recommended_next_step\\":\\"Review recent route changes and application error logs.\\",'
                    b'\\"pr_workflow_recommended\\":true,'
                    b'\\"safety_notes\\":\\"Human review is required before any change or deployment.\\"}"}]}}}'
                )

        return {"body": Body()}


def test_lambda_handler_uses_bedrock_for_enabled_cache_miss():
    fake_bedrock = FakeBedrockClient()
    incident_handler.SSM = None
    incident_handler.BEDROCK = fake_bedrock
    incident_handler.CACHE = {"version": 1, "entries": {}}
    os.environ["BEDROCK_DIAGNOSIS_ENABLED"] = "true"
    os.environ["BEDROCK_MODEL_ID"] = "anthropic.claude-3-haiku-20240307-v1:0"

    result = incident_handler.lambda_handler(
        {
            "source": "aws.cloudwatch",
            "detail-type": "CloudWatch Alarm State Change",
            "region": "us-east-1",
            "time": "2026-08-30T13:45:00Z",
            "detail": {
                "alarmName": "shp-weather-unclassified-error-rate",
                "previousState": {"value": "OK"},
                "state": {"value": "ALARM"},
                "configuration": {
                    "metrics": [
                        {
                            "metricStat": {
                                "metric": {
                                    "namespace": "SelfHealingPipeline/App",
                                    "name": "ErrorRate",
                                    "dimensions": {
                                        "InstanceId": "i-0fbe554d97e7d48b9",
                                        "Service": "weather",
                                    },
                                }
                            }
                        }
                    ]
                },
            },
        },
        None,
    )

    assert result["diagnosis"]["eligible"] is False
    assert result["diagnosis"]["reason"] == "bedrock_diagnosis_generated"
    assert result["diagnosis"]["human_review_required"] is True
    assert result["diagnosis"]["cache"] == {
        "hit": False,
        "fingerprint": "unknown_alarm|SelfHealingPipeline/App|ErrorRate|ec2_instance",
    }
    assert result["diagnosis"]["ai_diagnosis"]["status"] == "success"
    assert result["diagnosis"]["ai_diagnosis"]["result"]["category"] == "app_error_rate"
    assert result["diagnosis"]["ai_diagnosis"]["result"]["pr_workflow_recommended"] is True

    call = fake_bedrock.calls[0]
    assert call["modelId"] == "anthropic.claude-3-haiku-20240307-v1:0"
    prompt = call["messages"][0]["content"][0]["text"]
    assert "Sanitized incident payload" in prompt
    assert "Do not include shell commands" in prompt

    os.environ.pop("BEDROCK_DIAGNOSIS_ENABLED", None)
    os.environ.pop("BEDROCK_MODEL_ID", None)


def test_bedrock_diagnosis_falls_back_to_invoke_model_when_converse_is_not_allowed():
    fake_bedrock = FakeBedrockInvokeFallbackClient()
    incident_handler.BEDROCK = fake_bedrock
    os.environ["BEDROCK_DIAGNOSIS_ENABLED"] = "true"
    os.environ["BEDROCK_MODEL_ID"] = "anthropic.claude-3-haiku-20240307-v1:0"

    result = incident_handler.request_bedrock_diagnosis(
        {
            "schema": "self-healing-pipeline.diagnosis.v1",
            "alarm": {"name": "shp-weather-unclassified-error-rate"},
            "metric": {
                "namespace": "SelfHealingPipeline/App",
                "metric_name": "ErrorRate",
            },
            "resource": {
                "type": "ec2_instance",
                "id": "i-0fbe554d97e7d48b9",
            },
            "controls": {
                "raw_logs_included": False,
                "ai_execution_allowed": False,
                "automatic_pr_allowed": False,
                "approved_remediation_only": True,
            },
        }
    )

    assert result["status"] == "success"
    assert result["api"] == "invoke_model"
    assert result["result"]["category"] == "app_error_rate"
    assert len(fake_bedrock.converse_calls) == 1
    assert len(fake_bedrock.invoke_model_calls) == 1

    body = fake_bedrock.invoke_model_calls[0]["body"]
    assert "anthropic_version" in body
    assert "bedrock-2023-05-31" in body

    os.environ.pop("BEDROCK_DIAGNOSIS_ENABLED", None)
    os.environ.pop("BEDROCK_MODEL_ID", None)


def test_bedrock_diagnosis_supports_nova_micro_invoke_model_payload():
    fake_bedrock = FakeNovaBedrockClient()
    incident_handler.BEDROCK = fake_bedrock
    os.environ["BEDROCK_DIAGNOSIS_ENABLED"] = "true"
    os.environ["BEDROCK_MODEL_ID"] = "amazon.nova-micro-v1:0"

    result = incident_handler.request_bedrock_diagnosis(
        {
            "schema": "self-healing-pipeline.diagnosis.v1",
            "alarm": {"name": "shp-weather-unclassified-error-rate"},
            "metric": {
                "namespace": "SelfHealingPipeline/App",
                "metric_name": "ErrorRate",
            },
            "resource": {
                "type": "ec2_instance",
                "id": "i-0fbe554d97e7d48b9",
            },
            "controls": {
                "raw_logs_included": False,
                "ai_execution_allowed": False,
                "automatic_pr_allowed": False,
                "approved_remediation_only": True,
            },
        }
    )

    assert result["status"] == "success"
    assert result["api"] == "invoke_model"
    assert result["model_id"] == "amazon.nova-micro-v1:0"
    assert result["result"]["category"] == "app_error_rate"

    body = fake_bedrock.calls[1][1]["body"]
    assert "inferenceConfig" in body
    assert "maxTokens" in body
    assert "anthropic_version" not in body

    os.environ.pop("BEDROCK_DIAGNOSIS_ENABLED", None)
    os.environ.pop("BEDROCK_MODEL_ID", None)


def test_bedrock_diagnosis_supports_us_nova_micro_inference_profile_payload():
    fake_bedrock = FakeNovaBedrockClient()
    incident_handler.BEDROCK = fake_bedrock
    os.environ["BEDROCK_DIAGNOSIS_ENABLED"] = "true"
    os.environ["BEDROCK_MODEL_ID"] = "us.amazon.nova-micro-v1:0"

    result = incident_handler.request_bedrock_diagnosis(
        {
            "schema": "self-healing-pipeline.diagnosis.v1",
            "alarm": {"name": "shp-weather-unclassified-error-rate"},
            "metric": {
                "namespace": "SelfHealingPipeline/App",
                "metric_name": "ErrorRate",
            },
            "resource": {
                "type": "ec2_instance",
                "id": "i-0fbe554d97e7d48b9",
            },
            "controls": {
                "raw_logs_included": False,
                "ai_execution_allowed": False,
                "automatic_pr_allowed": False,
                "approved_remediation_only": True,
            },
        }
    )

    assert result["status"] == "success"
    assert result["api"] == "invoke_model"
    assert result["model_id"] == "us.amazon.nova-micro-v1:0"
    assert result["result"]["category"] == "app_error_rate"

    body = fake_bedrock.calls[1][1]["body"]
    assert "inferenceConfig" in body
    assert "anthropic_version" not in body

    os.environ.pop("BEDROCK_DIAGNOSIS_ENABLED", None)
    os.environ.pop("BEDROCK_MODEL_ID", None)
