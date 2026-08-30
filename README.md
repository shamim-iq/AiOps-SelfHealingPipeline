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
