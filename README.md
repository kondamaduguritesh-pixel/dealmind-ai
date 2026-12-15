# DealMind AI

DealMind is a sales intelligence workspace that helps teams understand customer conversations, manage deals, and use persistent Hindsight memory to prepare better follow-ups.

## Project status

This repository is the initial shared scaffold. The frontend framework is intentionally pending the team's choice. The backend currently provides a FastAPI health endpoint; CRM, LLM, and Hindsight workflows will be implemented behind the shared contracts in `docs/api-contracts.md`.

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

## Frontend quick start

Requires Node.js 20 or newer.

```powershell
cd frontend
npm install
Copy-Item .env.example .env.local
npm run dev
```

The frontend is available at `http://localhost:3000`. Its initial dashboard is a UI scaffold; product data and AI workflows will be connected to the API as those modules are implemented.

Do not place API keys in frontend code or commit real credentials. Configure organization-scoped database access before exposing customer data.

