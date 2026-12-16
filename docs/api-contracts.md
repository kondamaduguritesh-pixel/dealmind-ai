# DealMind API contracts (initial)

Base URL: `http://localhost:8000` in development. Product endpoints use `/api/v1`. JSON responses use ISO 8601 UTC timestamps and explicit currency codes. Every organization-owned resource must be authorized and scoped by organization on the server; clients must not choose an organization scope that the authenticated user does not belong to.

## Health

`GET /health`

```json
{"status":"ok","service":"dealmind-api"}
```

## Demo Hindsight workflow

These initial unauthenticated routes are for synthetic demo data only. They create a separate Hindsight bank per customer under the configured `HINDSIGHT_ORGANIZATION_ID`; the configured organization is fixed for the demo instance. Do not use these routes for real customer data or multi-organization deployments.

`POST /api/v1/demo/conversations`

```json
{"customer_name":"Alex Morgan","company":"TechNova","transcript":"Alex is interested, but the quoted price exceeds the approved budget of INR 50,000. Finance approval is still needed."}
```

Stores the transcript in Hindsight using retain. Returns `status`, `bank_id`, and a confirmation message.

`POST /api/v1/demo/meeting-brief`

```json
{"customer_name":"Alex Morgan","company":"TechNova","question":"Prepare me for my next meeting. What should I know and discuss?"}
```

Uses Hindsight recall and reflect. Returns a generated brief plus the retrieved memories for evidence inspection. Reflect may rely on the LLM/provider configured for the Hindsight Cloud bank.

## Planned shared entities

- **Customer:** `id`, `name`, `company`, `email`, `industry`, `created_at`
- **Deal:** `id`, `customer_id`, `title`, `value`, `currency`, `stage`, `status`, `expected_close_date`
- **Conversation:** `id`, `customer_id`, `deal_id`, `transcript`, `summary`, `analysis`, `created_at`
- **Analysis:** `summary`, `customer_needs[]`, `objections[]`, `preferences[]`, `commitments[]`, `next_steps[]`
- **Recommendation:** `id`, `customer_id`, `deal_id`, `action`, `rationale`, `evidence[]`, `created_at`
- **Memory evidence:** `source_type`, `source_id`, `content`, `observed_at`; include attribution so recommendations can be traced to prior interactions/outcomes.

## Planned endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/v1/customers` | List customers in the authenticated organization |
| POST | `/api/v1/customers` | Create a customer |
| GET | `/api/v1/customers/{customer_id}` | Read customer profile and timeline |
| POST | `/api/v1/deals` | Create a deal for a customer |
| GET | `/api/v1/deals` | List/filter organization deals |
| POST | `/api/v1/customers/{customer_id}/conversations` | Analyze and store a transcript, then retain relevant context in Hindsight |
| POST | `/api/v1/customers/{customer_id}/brief` | Recall relevant history and return an evidence-backed meeting brief |
| POST | `/api/v1/deals/{deal_id}/outcomes` | Record win/loss outcome and retain the experience for future learning |
| GET | `/api/v1/memory/events` | Inspect authorized memory activity and evidence attribution |

Keep concrete request/response Pydantic schemas and this document aligned as routes evolve. The demo UI displays recalled memories as evidence; do not claim a team-wide pattern from a single deal.

