import argparse
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


APP_ERROR_RATE_PATCH = """diff --git a/app/main.py b/app/main.py
--- a/app/main.py
+++ b/app/main.py
@@ -124,3 +124,8 @@ def health() -> dict[str, str]:
 @app.get("/ready")
 def ready() -> dict[str, str]:
     return {"status": "ready"}
+
+
+@app.get("/api/status")
+def api_status() -> dict[str, str]:
+    return {"service": "weather", "status": "ready"}
diff --git a/tests/test_app.py b/tests/test_app.py
--- a/tests/test_app.py
+++ b/tests/test_app.py
@@ -27,3 +27,10 @@ def test_unknown_city_uses_placeholder_data() -> None:
     assert body["source"] == "local-fixture"
     assert body["weather"]["city"] == "Chicago"
     assert body["weather"]["temperature_f"] is None
+
+
+def test_api_status_returns_service_readiness() -> None:
+    response = client.get("/api/status")
+
+    assert response.status_code == 200
+    assert response.json() == {"service": "weather", "status": "ready"}
"""


APP_LATENCY_PATCH = """diff --git a/app/main.py b/app/main.py
--- a/app/main.py
+++ b/app/main.py
@@ -4,6 +4,7 @@ from typing import Any
 
 from fastapi import FastAPI, Query
 from fastapi.responses import FileResponse
+from fastapi.responses import JSONResponse
 from fastapi.staticfiles import StaticFiles
@@ -124,3 +125,15 @@ def health() -> dict[str, str]:
 @app.get("/ready")
 def ready() -> dict[str, str]:
     return {"status": "ready"}
+
+
+@app.get("/api/performance")
+def performance() -> JSONResponse:
+    return JSONResponse(
+        {
+            "service": "weather",
+            "status": "ready",
+            "cache_mode": "local-fixture",
+        },
+        headers={"Cache-Control": "public, max-age=60"},
+    )
diff --git a/tests/test_app.py b/tests/test_app.py
--- a/tests/test_app.py
+++ b/tests/test_app.py
@@ -27,3 +27,11 @@ def test_unknown_city_uses_placeholder_data() -> None:
     assert body["source"] == "local-fixture"
     assert body["weather"]["city"] == "Chicago"
     assert body["weather"]["temperature_f"] is None
+
+
+def test_performance_endpoint_sets_short_cache_header() -> None:
+    response = client.get("/api/performance")
+
+    assert response.status_code == 200
+    assert response.json()["cache_mode"] == "local-fixture"
+    assert response.headers["cache-control"] == "public, max-age=60"
"""


PATCH_BY_CATEGORY = {
    "app_error_rate": APP_ERROR_RATE_PATCH,
    "app_latency": APP_LATENCY_PATCH,
}


def _load_json(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as source:
        data = json.load(source)

    if not isinstance(data, dict):
        raise ValueError("diagnosis input must be a JSON object")

    return data


def _diagnosis_section(data: dict[str, Any]) -> dict[str, Any]:
    diagnosis = data.get("diagnosis", data)
    if not isinstance(diagnosis, dict):
        raise ValueError("diagnosis section must be a JSON object")

    return diagnosis


def _diagnosis_result(diagnosis: dict[str, Any]) -> dict[str, Any]:
    ai_diagnosis = diagnosis.get("ai_diagnosis")
    if isinstance(ai_diagnosis, dict) and isinstance(ai_diagnosis.get("result"), dict):
        return ai_diagnosis["result"]

    cache = diagnosis.get("cache")
    if isinstance(cache, dict) and isinstance(cache.get("entry"), dict):
        return cache["entry"]

    return {}


def _payload(diagnosis: dict[str, Any]) -> dict[str, Any]:
    payload = diagnosis.get("payload")
    if not isinstance(payload, dict):
        raise ValueError("diagnosis payload is required")

    return payload


def _slug(value: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return cleaned[:60] or "unknown-incident"


def build_proposal(data: dict[str, Any], approved_by: str) -> dict[str, Any]:
    diagnosis = _diagnosis_section(data)
    payload = _payload(diagnosis)
    result = _diagnosis_result(diagnosis)
    cache = diagnosis.get("cache", {})
    alarm = payload.get("alarm", {})
    metric = payload.get("metric", {})

    category = str(result.get("category") or payload.get("classification", {}).get("category", "unknown_alarm"))
    fingerprint = str(cache.get("fingerprint", f"{category}|unknown")) if isinstance(cache, dict) else category
    branch_slug = _slug(fingerprint)

    return {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "approved_by": approved_by,
        "branch": f"ai-proposal/{branch_slug}",
        "title": f"Propose fix for {category.replace('_', ' ')}",
        "category": category,
        "fingerprint": fingerprint,
        "alarm_name": str(alarm.get("name", "unknown")),
        "metric_name": str(metric.get("metric_name", "unknown")),
        "suspected_cause": str(result.get("suspected_cause", "Review the sanitized diagnosis before changing code.")),
        "recommended_next_step": str(result.get("recommended_next_step", "Review and apply an approved patch manually.")),
        "safety_notes": str(result.get("safety_notes", "Human review is required before merge or deployment.")),
        "patch_available": category in PATCH_BY_CATEGORY,
    }


def render_pr_body(proposal: dict[str, Any]) -> str:
    return f"""# {proposal["title"]}

## Diagnosis

- Alarm: `{proposal["alarm_name"]}`
- Category: `{proposal["category"]}`
- Metric: `{proposal["metric_name"]}`
- Fingerprint: `{proposal["fingerprint"]}`

## Proposed Fix

{proposal["recommended_next_step"]}

## Suspected Cause

{proposal["suspected_cause"]}

## Safety

{proposal["safety_notes"]}

This PR is a proposal only. It requires human review, normal CI, manual merge approval, and the existing GitHub Actions deployment path.
"""


def render_owner_commands(proposal: dict[str, Any]) -> str:
    apply_patch_line = "git apply --ignore-whitespace ops/pr-proposals/{slug}/proposed_changes.patch".format(
        slug=_slug(proposal["fingerprint"])
    )
    return f"""#!/usr/bin/env bash
set -euo pipefail

git checkout main
git pull
git checkout -b {proposal["branch"]}
{apply_patch_line}
pytest
git status

# After human review:
# git add app/main.py tests/test_app.py
# git commit -m "{proposal["title"]}"
# git push -u origin {proposal["branch"]}
# gh pr create --title "{proposal["title"]}" --body-file ops/pr-proposals/{_slug(proposal["fingerprint"])}/PR_BODY.md
"""


def write_proposal(input_path: Path, output_root: Path, approved_by: str) -> Path:
    data = _load_json(input_path)
    proposal = build_proposal(data, approved_by)
    proposal_dir = output_root / _slug(proposal["fingerprint"])
    proposal_dir.mkdir(parents=True, exist_ok=True)

    (proposal_dir / "proposal.json").write_text(
        json.dumps(proposal, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (proposal_dir / "PR_BODY.md").write_text(render_pr_body(proposal), encoding="utf-8")
    (proposal_dir / "owner-commands.sh").write_text(render_owner_commands(proposal), encoding="utf-8")

    patch = PATCH_BY_CATEGORY.get(proposal["category"])
    if patch:
        (proposal_dir / "proposed_changes.patch").write_text(patch, encoding="utf-8")

    return proposal_dir


def main() -> None:
    parser = argparse.ArgumentParser(description="Create a human-reviewed PR proposal package.")
    parser.add_argument("--diagnosis-file", required=True, type=Path)
    parser.add_argument("--output-dir", default=Path("ops/pr-proposals"), type=Path)
    parser.add_argument("--approved-by", required=True)
    args = parser.parse_args()

    proposal_dir = write_proposal(args.diagnosis_file, args.output_dir, args.approved_by)
    print(f"PR proposal written to {proposal_dir}")


if __name__ == "__main__":
    main()
