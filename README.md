# DealMind AI

DealMind is a sales intelligence workspace that helps teams understand customer conversations, manage deals, and use persistent Hindsight memory to prepare better follow-ups.

## Project status

This repository contains the initial DealMind app shell and a FastAPI backend with a demo Hindsight retain-and-recall workflow. CRM persistence, authentication, and production organization isolation remain to be implemented behind the shared contracts in `docs/api-contracts.md`.

## Repository layout

```text
backend/       FastAPI service
database/      Supabase schema and migrations
demo/          Synthetic demo data
docs/          Architecture and API contracts
frontend/      To be initialized after choosing a framework
tests/         Backend and integration tests
```

## Backend quick start

Requires Python 3.11 or newer.

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
uvicorn app.main:app --reload
```

The API is available at `http://localhost:8000`; interactive API docs are at `http://localhost:8000/docs`.

### Hindsight demo workflow

Set `HINDSIGHT_API_KEY`, `HINDSIGHT_BASE_URL`, and `HINDSIGHT_ORGANIZATION_ID` in `backend/.env`. The API creates a separate Hindsight bank for each customer within the configured demo organization. Use `POST /api/v1/demo/conversations` to retain a synthetic sales transcript, then `POST /api/v1/demo/meeting-brief` to recall history and generate a Hindsight reflection. These unauthenticated demo routes use one configured demo organization and must not be used with real or multi-organization customer data.

## Frontend quick start

Requires Node.js 20 or newer.

```powershell
cd frontend
npm install
Copy-Item .env.example .env.local
npm run dev
```

The frontend is available at `http://localhost:3000`. The dashboard includes a synthetic-data panel that calls the Hindsight demo retain and meeting-brief endpoints. Other CRM and analytics modules are still planned.

Do not place API keys in frontend code or commit real credentials. Configure organization-scoped database access before exposing customer data.

