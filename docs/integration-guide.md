# Team integration guide

This guide coordinates the parallel DealMind branches. Keep each contributor's changes in their assigned area, and merge through pull requests so integration conflicts are visible.

## Ownership and boundaries

| Owner | Focus | Preferred area | Coordinate before changing |
|---|---|---|---|
| Project lead | Backend composition and final integration | `backend/app/main.py`, integration documentation, shared wiring | Route registration, shared settings, API contracts |
| Anishka | Structured customer and deal records | `database/` and CRM-specific backend modules | Supabase configuration, shared API contracts |
| Manogna | Transcript analysis and evidence-based deal recommendations | Conversation analysis module and its schemas | Hindsight calls, CRM persistence, shared API contracts |
| Venu | Persistent customer memory using Hindsight | Hindsight service and memory routes | Shared settings, route registration, API contracts |
| Jitin | To be assigned when available | Agree with project lead before coding | Any shared files |
| Kavya | Frontend | `frontend/` | API contract changes and shared UI components |

These are working boundaries, not permission to assume unfinished provider integrations are production-ready. Keep demo behavior clearly labeled and use synthetic data.

## Integration rules

- Product APIs use `/api/v1`; keep the synthetic Hindsight demo routes under `/api/v1/demo` until authentication and organization authorization are implemented.
- Validate input and output with Pydantic. Document changed request/response shapes in `docs/api-contracts.md` in the same change.
- Supabase owns structured CRM records. Hindsight owns contextual memory. Store links such as customer, conversation, and deal IDs in memory metadata when supported; do not duplicate the CRM as unstructured memory.
- Every memory operation must be tied to the correct customer and organization. Never accept an organization scope from an untrusted client without server-side authorization.
- Include evidence with generated recommendations and briefs. Mark unknowns instead of filling gaps with guesses.
- Keep Hindsight, Supabase, and model credentials on the backend. Commit only `.env.example` placeholders, never `.env` files or real keys.
- Use ISO 8601 UTC timestamps and explicit currency codes.
- Avoid edits to another owner's module. For any shared file change, coordinate the contract and merge order with the project lead first.

## Suggested merge sequence

1. Review and merge Anishka's CRM schema and persistence boundary.
2. Review and merge Venu's Hindsight service while preserving per-customer and per-organization isolation.
3. Review and merge Manogna's analysis module and evidence schema.
4. Integrate the modules behind the documented customer conversation and meeting brief workflows; register routers once in `backend/app/main.py`.
5. Connect Kavya's frontend to the agreed API contract and verify the full synthetic-data demo manually.
6. Add Jitin's work after agreeing on a distinct module and contract.

If a dependency is not merged yet, use a typed interface or document the dependency; do not add pretend provider responses to make the flow look complete.

## Local integration run

From the repository root in Windows PowerShell, start the backend in one terminal:

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
uvicorn app.main:app --reload
```

Start the frontend in a second terminal:

```powershell
cd frontend
npm run dev
```

The frontend expects the API at `http://localhost:8000` unless configured otherwise. The authenticated CRM workspace is the real-data flow; the optional Conversation Lab synthetic demo must use synthetic details only.

The backend reads `APP_CORS_ORIGINS` from `backend/.env` as a comma-separated list. Keep `http://localhost:3000` for local development and add the deployed frontend origin when deploying; do not use `*` while credentials are enabled.

## Current integrated workflows

- Supabase Auth validates the browser session. The backend validates the bearer
  token and resolves the selected organization from the caller's memberships.
- CRM customer and deal CRUD, pagination, and analytics use the caller token so
  Supabase RLS applies to the database requests.
- Conversation Lab selects a customer from the authenticated organization's
  CRM directory. The API derives organization/customer identity from the
  authorized request and stores Hindsight memory in a stable bank keyed by
  organization and customer IDs.
- Customer meeting briefs and history chat are authorized by the same CRM
  customer lookup. The history assistant combines that customer's recent CRM
  evidence with only that customer's Hindsight bank, and checks generated
  citations against exact source excerpts.
- If Hindsight retention fails after a CRM conversation insert, use the
  memory-only retry endpoint with the saved conversation ID; do not submit the
  transcript again.
- The database migration files are historical artifacts. Apply each migration
  only once in order to the intended Supabase project; do not rerun an applied
  migration or reset a database containing project data.

## Branch handoff

Each contributor should push a feature branch and open a pull request. Before requesting review, check `git status`, confirm only assigned files changed, and include the feature summary, changed API contracts, configuration requirements, and manual verification steps in the PR description. The project lead reviews and integrates; contributors should not push directly to `main`.
