# DealMind AI

DealMind is a sales intelligence workspace that helps teams understand customer conversations, manage deals, and use persistent Hindsight memory to prepare better follow-ups.

## Project status

This repository contains the DealMind CRM workspace, Supabase-backed authentication and CRM persistence, and a FastAPI backend for organization-scoped CRM and Hindsight memory workflows. The frontend supports existing-user sign-in and email/SMS OTP registration; apply the forward registration migration and configure Supabase Auth providers as described in `database/README.md` before enabling new registrations.

## Repository layout

```text
backend/       FastAPI service
database/      Supabase schema and migrations
demo/          Synthetic demo data
docs/          Architecture and API contracts
frontend/      Next.js customer, deal, conversation, and intelligence workspace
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

The frontend is available at `http://localhost:3000`. It supports Supabase sign-in and registration, organization-scoped customer and deal management, CRM-linked conversation capture, Groq transcript analysis, Hindsight-backed customer briefs, evidence-cited customer-history chat, and live CRM analytics. Configure the frontend Supabase URL and publishable key in `frontend/.env.local`, and set the API URL to the backend origin. The optional synthetic demo is labeled and separate from CRM data.

Do not place API keys in frontend code or commit real credentials. Configure organization-scoped database access before exposing customer data.

