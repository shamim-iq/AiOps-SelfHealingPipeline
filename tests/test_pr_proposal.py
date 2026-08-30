import importlib.util
import json
from pathlib import Path


SCRIPT_PATH = Path(__file__).resolve().parents[1] / "ops" / "propose_weather_fix.py"
SPEC = importlib.util.spec_from_file_location("propose_weather_fix", SCRIPT_PATH)
propose_weather_fix = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(propose_weather_fix)


def test_write_proposal_creates_human_review_package(tmp_path):
    diagnosis_file = tmp_path / "diagnosis.json"
    diagnosis_file.write_text(
        json.dumps(
            {
                "diagnosis": {
                    "cache": {
                        "fingerprint": "unknown_alarm|SelfHealingPipeline/App|ErrorRate|ec2_instance"
                    },
                    "ai_diagnosis": {
                        "result": {
                            "category": "app_error_rate",
                            "suspected_cause": "The app is returning more errors than expected.",
                            "recommended_next_step": "Add app-level status visibility.",
                            "pr_workflow_recommended": True,
                            "safety_notes": "Human review is required.",
                        }
                    },
                    "payload": {
                        "alarm": {"name": "shp-weather-unclassified-error-rate"},
                        "metric": {"metric_name": "ErrorRate"},
                        "classification": {"category": "unknown_alarm"},
                        "controls": {
                            "raw_logs_included": False,
                            "ai_execution_allowed": False,
                            "automatic_pr_allowed": False,
                            "approved_remediation_only": True,
                        },
                    },
                }
            }
        ),
        encoding="utf-8",
    )

    proposal_dir = propose_weather_fix.write_proposal(
        diagnosis_file,
        tmp_path / "proposals",
        "iqbalshamim00@example.com",
    )

    assert (proposal_dir / "proposal.json").exists()
    assert (proposal_dir / "PR_BODY.md").exists()
    assert (proposal_dir / "owner-commands.sh").exists()
    assert (proposal_dir / "proposed_changes.patch").exists()

    proposal = json.loads((proposal_dir / "proposal.json").read_text(encoding="utf-8"))
    assert proposal["approved_by"] == "iqbalshamim00@example.com"
    assert proposal["branch"].startswith("ai-proposal/")
    assert proposal["category"] == "app_error_rate"
    assert proposal["patch_available"] is True

    pr_body = (proposal_dir / "PR_BODY.md").read_text(encoding="utf-8")
    assert "This PR is a proposal only" in pr_body
    assert "Human review is required" in pr_body

    owner_commands = (proposal_dir / "owner-commands.sh").read_text(encoding="utf-8")
    assert "git checkout -b ai-proposal/" in owner_commands
    assert "gh pr create" in owner_commands
    assert "git push" in owner_commands
