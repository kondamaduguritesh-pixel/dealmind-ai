# DealMind API contracts (initial)

Base URL: `http://localhost:8000` in development. Product endpoints use `/api/v1`. JSON responses use ISO 8601 UTC timestamps and explicit currency codes. Every organization-owned resource must be authorized and scoped by organization on the server; clients must not choose an organization scope that the authenticated user does not belong to.

## Authentication and registration

The frontend uses Supabase Auth directly for email-or-phone/password sign-in and
registration. Registration collects first name, last name, a unique username,
email, mobile number in E.164 format, and password. Verification uses the
configured Supabase email confirmation flow or SMS OTP; an account is not
provisioned with a DealMind profile until that
channel is verified. Email, mobile number, and case-insensitive username
uniqueness are enforced by the forward migration described in
`database/README.md`. After sign-in, the frontend calls the authenticated
`ensure_personal_workspace()` database function; this can create a personal
workspace only for the caller and does not grant access to an existing user's
organization. Product API requests use the Supabase Auth bearer token.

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

## Conversation intelligence (synthetic/demo workflow)

`POST /api/v1/conversations/analyze`

Analyzes a supplied transcript using the backend Groq provider. It does not call Hindsight or CRM and does not persist data. Findings about needs, preferences, objections/risks, commitments, and next steps include exact transcript quotes, which the backend validates. `certainty` is `explicit` when a quote directly states the finding and `inferred` for suggested sales actions. Missing `GROQ_API_KEY`, provider failures, or invalid/unsupported provider evidence return HTTP `503`; invalid transcript input returns FastAPI's standard `422` validation response.

Request:

```json
{
  "transcript": "Customer: We need single sign-on and prefer a monthly plan. The quoted price is above our budget. I will send the security questionnaire by Friday."
}
```

Response (shape):

```json
{
  "summary": "Customer: We need single sign-on and prefer a monthly plan. The quoted price is above our budget. I will send the security questionnaire by Friday.",
  "customer_needs": [{"text": "Customer: We need single sign-on and prefer a monthly plan.", "evidence": ["Customer: We need single sign-on and prefer a monthly plan."], "certainty": "explicit"}],
  "preferences": [{"text": "Customer: We need single sign-on and prefer a monthly plan.", "evidence": ["Customer: We need single sign-on and prefer a monthly plan."], "certainty": "explicit"}],
  "objections_and_risks": [{"text": "The quoted price is above our budget.", "evidence": ["The quoted price is above our budget."], "certainty": "explicit"}],
  "commitments": [{"text": "I will send the security questionnaire by Friday.", "evidence": ["I will send the security questionnaire by Friday."], "certainty": "explicit"}],
  "next_steps": [{"text": "I will send the security questionnaire by Friday.", "evidence": ["I will send the security questionnaire by Friday."], "certainty": "explicit"}],
  "suggested_action": {"action": "Address the stated objection and confirm what would resolve it.", "rationale": "The transcript contains an explicit concern or risk; clarify its impact and resolution before advancing.", "evidence": ["The quoted price is above our budget."], "certainty": "inferred"}
}
```

The response shape is unchanged. If no evidence is found, the provider should return empty arrays and a general discovery action with no evidence.

## Combined demo analysis and memory workflow

`POST /api/v1/demo/intelligence/conversations`

This synthetic-data-only workflow runs the Groq transcript analyzer, then retains the same transcript in the customer's isolated Hindsight bank. It returns both the analysis and a memory receipt with the bank ID. This endpoint is not authenticated and must not be used for real customer data or multi-organization deployments.

Request:

```json
{
  "customer_name": "Alex Morgan",
  "company": "TechNova",
  "transcript": "Alex needs single sign-on and prefers a monthly plan. The quoted price exceeds the budget of INR 50,000. I will send the security questionnaire by Friday."
}
```

Response shape:

```json
{
  "analysis": {
    "summary": "Alex needs single sign-on and prefers a monthly plan. The quoted price exceeds the budget of INR 50,000. I will send the security questionnaire by Friday.",
    "customer_needs": [{"text": "Alex needs single sign-on and prefers a monthly plan.", "evidence": ["Alex needs single sign-on and prefers a monthly plan."], "certainty": "explicit"}],
    "preferences": [{"text": "Alex needs single sign-on and prefers a monthly plan.", "evidence": ["Alex needs single sign-on and prefers a monthly plan."], "certainty": "explicit"}],
    "objections_and_risks": [{"text": "The quoted price exceeds the budget of INR 50,000.", "evidence": ["The quoted price exceeds the budget of INR 50,000."], "certainty": "explicit"}],
    "commitments": [{"text": "I will send the security questionnaire by Friday.", "evidence": ["I will send the security questionnaire by Friday."], "certainty": "explicit"}],
    "next_steps": [{"text": "I will send the security questionnaire by Friday.", "evidence": ["I will send the security questionnaire by Friday."], "certainty": "explicit"}],
    "suggested_action": {
      "action": "Address the stated objection and confirm what would resolve it.",
      "rationale": "The transcript contains an explicit concern or risk; clarify its impact and resolution before advancing.",
      "evidence": ["The quoted price exceeds the budget of INR 50,000."],
      "certainty": "inferred"
    }
  },
  "memory": {
    "status": "retained",
    "bank_id": "customer-specific-bank-id",
    "message": "Conversation sent to Hindsight for memory processing."
  }
}
```

The evidence arrays contain transcript-backed findings; their exact contents depend on the submitted transcript. Use `POST /api/v1/demo/meeting-brief` afterward to demonstrate Hindsight recall for the same customer.

## Planned shared entities

- **Customer:** `id`, `name`, `company`, `email`, `industry`, `created_at`
- **Deal:** `id`, `customer_id`, `owner_user_id` (nullable), `title`, `value`, `currency_code`, `stage`, `status`, `expected_close_date` (nullable calendar date, `YYYY-MM-DD`), `deleted_at` (nullable ISO 8601 UTC timestamp)
- **Conversation:** `id`, `customer_id`, `deal_id` (nullable), `channel`, `occurred_at` (ISO 8601 UTC timestamp), `transcript`, `summary`, `analysis`, `created_at`
- **Analysis:** `summary`, `customer_needs[]`, `objections[]`, `preferences[]`, `commitments[]`, `next_steps[]`
- **Recommendation:** `id`, `customer_id`, `deal_id`, `action`, `rationale`, `evidence[]`, `created_at`
- **Memory evidence:** `source_type`, `source_id`, `content`, `observed_at`; include attribution so recommendations can be traced to prior interactions/outcomes.

## CRM permissions and lifecycle

Authenticated organization members may read, create, and update CRM records belonging to their organizations. Row Level Security must enforce membership; the server derives the authorized organization and clients must not choose an organization scope as authorization. Members currently have the same CRM permissions; there is no member hard-delete access.

A deal's `owner_user_id` may be null while unassigned. When set, the user must belong to the same organization as the deal. The database may store this as `deals.owner_id`; the API exposes `owner_user_id`.

Deals are soft-deleted by setting `deleted_at`. Normal deal lists exclude soft-deleted rows, while linked conversation history and Hindsight evidence are retained. Hard deletion is restricted; the conversation-to-deal foreign key must prevent cascading deletion of conversations.

CRM requests use `Authorization: Bearer <Supabase access token>`. The backend
validates the token with Supabase Auth, resolves organization membership using
that same caller token, and uses the caller token for all CRM PostgREST requests
so RLS applies. Create request bodies must not include `organization_id`; the
server adds the membership-derived value. When a user belongs to multiple
organizations, `X-Organization-ID` selects among memberships already verified
for that user; it is not an authorization claim. If the user has one
membership, the header may be omitted.

Customer and deal list responses use `{ "items": [...], "next_cursor": null }`.
`limit` defaults to 50 and is capped at 100. `cursor` is an opaque decimal
offset string returned as `next_cursor`. Customer detail returns
`{ "customer": {...}, "deals": [...], "conversations": [...] }`; deals are
active only and conversations are newest first. Create customer and create deal
return the created record with HTTP 201. Deal list filters accept
`customer_id`, `stage`, and `status`; soft-deleted deals are excluded.

`POST /api/v1/customers/{customer_id}/conversations` accepts `deal_id` (optional),
`subject` (optional), `channel`, `occurred_at` (timezone required),
`participants` (optional array), `transcript`, `source_uri`, and `external_id`.
The customer ID comes from the path. The backend analyzes the transcript and
generates `summary` and `analysis`, fills `organization_id`, stores the
structured source record in Supabase, and retains the transcript in an
Hindsight bank namespaced by
organization and customer IDs. On success it returns
`{ "conversation": {...}, "memory": { "status": "retained", "bank_id": "..." } }`
with HTTP 201. If Hindsight retention fails after the CRM insert, the endpoint
returns HTTP 502 with a structured partial-success body containing the saved
conversation and analysis, so the UI can show the CRM record without asking the
user to submit it again. Analysis uses the configured server-side Groq provider
and extracts needs, preferences, objections, commitments, follow-up steps,
budget/pricing, competitors, buying signals, stakeholders, technical and security
requirements, timelines, purchase intent, risks, and unanswered questions. Every
finding's quoted evidence is validated against the source transcript. Hindsight
memories are never written to Supabase.

Conversation creation persists the transcript before calling Groq. If Groq is
unavailable, the API returns HTTP 503 with `code: "transcript_analysis_failed"`,
`crm_saved: true`, and the saved conversation. Retry the same submission using
the same `external_id`; the existing record is reused and analysis is attempted
again. The user must not lose the transcript when the provider is unavailable.

Clients send a stable `external_id` as the conversation idempotency key. If a
request is repeated after an ambiguous network failure, the backend returns the
already saved conversation only when the same organization, customer, key, and
transcript match. A reused key with different transcript content is rejected.
The frontend does not automatically retry conversation-creation POST requests.
For a saved conversation whose memory retention failed, use
`POST /api/v1/customers/{customer_id}/conversations/{conversation_id}/memory-retry`;
this reads the existing CRM transcript and retries only Hindsight retention.
Hindsight uses the stable conversation document ID with upsert semantics, so
repeating this memory-only operation does not create a second conversation or
duplicate document.

Email registration sends `emailRedirectTo` to the configured frontend origin.
Depending on the Supabase Auth email template, users may receive a numeric OTP
or a confirmation link. Configure that origin in Supabase Auth's allowed
redirect URLs. A confirmation link completes verification and establishes a
session; SMS verification uses an OTP.

`POST /api/v1/customers/{customer_id}/brief` accepts
`{"question":"Prepare me for my next meeting. What should I know and discuss?"}`
and returns `customer_id`, `question`, `brief`, and `recalled_memories` with
`type` and `text` evidence fields. Both recall and reflection use the same
organization/customer Hindsight bank as conversation retention.

`POST /api/v1/customers/{customer_id}/chat` accepts a question and up to 12
session-only user/assistant messages. It loads recent conversations and active
deals only for the path customer and authorized organization, then recalls that
customer's Hindsight bank. The response separates cited `facts`, cited
`recommendations`, and `unknowns`; every included claim must cite a source ID
and an exact quote present in its source. Unsupported or mismatched citations
are omitted. If Hindsight is unavailable, CRM-only evidence may still be used
and `memory_available` is false. If no evidence exists, the endpoint returns a
clear unknown without asking the model to invent an answer.

Customer create body:

```json
{
  "name": "Alex Morgan",
  "company": "TechNova",
  "email": "alex@example.invalid",
  "industry": "Software",
  "website": "https://technova.example",
  "company_size": "51-200",
  "lifecycle_stage": "prospect",
  "external_id": "synthetic-customer-001",
  "notes": "Synthetic sample"
}
```

Deal create body (money and currency are both present or both omitted):

```json
{
  "customer_id": "uuid",
  "owner_user_id": null,
  "title": "Annual platform renewal",
  "value": 50000.00,
  "currency_code": "INR",
  "stage": "discovery",
  "status": "open",
  "probability_percent": 35,
  "expected_close_date": "2027-03-31",
  "external_id": "synthetic-deal-001"
}
```

Conversation create body:

```json
{
  "deal_id": "uuid",
  "subject": "Budget discovery",
  "channel": "video",
  "occurred_at": "2026-12-15T16:30:00Z",
  "participants": [{"name": "Alex Morgan", "role": "buyer"}],
  "transcript": "Synthetic conversation transcript with enough detail to analyze.",
  "source_uri": null,
  "external_id": "synthetic-conversation-001"
}
```

`organization_id` is not accepted in any create body; the server adds it from
the verified membership. Unknown request fields return `422`. A missing or
invalid token returns `401`; no membership returns `403`; an ambiguous
multi-organization request without a selector returns `409`; a selector that
does not match one of the caller's memberships returns `403`.

## CRM API endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/v1/analytics/overview` | Compute organization-scoped dashboard counts, stage totals, currency-aware pipeline values, customers with overdue deals, and close-date alerts |
| GET | `/api/v1/customers` | List customers in the authenticated organization |
| POST | `/api/v1/customers` | Create a customer |
| PATCH | `/api/v1/customers/{customer_id}` | Update a customer in the authenticated organization |
| GET | `/api/v1/customers/{customer_id}` | Read customer profile and timeline |
| POST | `/api/v1/deals` | Create a deal for a customer |
| GET | `/api/v1/deals` | List/filter organization deals |
| PATCH | `/api/v1/deals/{deal_id}` | Update an active deal |
| DELETE | `/api/v1/deals/{deal_id}` | Soft-delete a deal by setting `deleted_at`; linked conversations are retained |
| POST | `/api/v1/customers/{customer_id}/conversations` | Analyze and store a transcript, then retain relevant context in Hindsight |
| PATCH | `/api/v1/customers/{customer_id}/conversations/{conversation_id}` | Update conversation metadata; transcript and derived analysis are immutable after retention |
| POST | `/api/v1/customers/{customer_id}/conversations/{conversation_id}/memory-retry` | Retry Hindsight retention for an already saved conversation |
| POST | `/api/v1/customers/{customer_id}/brief` | Recall relevant history and return an evidence-backed meeting brief |
| POST | `/api/v1/customers/{customer_id}/chat` | Ask an authenticated, customer-scoped question with exact evidence citations |

Deal `value` is returned as a JSON number and must be paired with its explicit
`currency_code`. Deal deletion uses HTTP `DELETE` as a soft-delete operation;
the endpoint only writes `deleted_at` and never issues a SQL/PostgREST delete.
Conversation metadata can be updated, but transcript and analysis remain
unchanged so the stored Hindsight evidence does not become inconsistent.

The overview analytics endpoint excludes archived deals, scopes all reads to
the selected organization, and groups monetary measures by currency without
conversion. Win rate uses won divided by won plus lost deals. Weighted pipeline
is `null` if any open deal is missing its amount, currency, or probability.
Stage and customer-category counts use the database's stored values. Close-date
`customers_requiring_follow_up` counts distinct customers with an overdue open
deal. Close-date alerts use the server's current UTC calendar date; no historical conversion
trend is reported because stage-change history is not stored.

Deal outcomes and memory-event inspection remain planned endpoints; they are
not implemented by the current CRM router.

Keep concrete request/response Pydantic schemas and this document aligned as routes evolve. The demo UI displays recalled memories as evidence; do not claim a team-wide pattern from a single deal.

