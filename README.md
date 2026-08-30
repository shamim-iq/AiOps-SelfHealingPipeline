# Self-Healing Pipeline App

Local FastAPI static weather app for the self-healing DevSecOps lab. This app is the workload that later steps will package, deploy, monitor, break deliberately, remediate, and improve through human-reviewed pull requests.

## Run locally

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000.

## Run with Docker

```powershell
docker build -t self-healing-weather:local .
docker run --rm -p 8000:8000 self-healing-weather:local
```

Open http://127.0.0.1:8000.

## Endpoints

| Endpoint | Purpose |
|---|---|
| `/` | Static browser UI |
| `/api/weather?city=seattle` | Local deterministic weather data |
| `/health` | Runtime health check |
| `/ready` | Readiness check for later deployment gates |

## PR Proposal Workflow

Create a human-reviewed PR proposal package from a sanitized diagnosis:

```powershell
python ops/propose_weather_fix.py `
  --diagnosis-file ops/sample-reviewed-diagnosis-for-pr.json `
  --approved-by iqbalshamim00@example.com
```

The script writes `ops/pr-proposals/<fingerprint>/` with a PR body, owner commands, proposal metadata, and an optional patch for approved categories. It does not commit, push, merge, deploy, or execute AI-generated shell commands.
