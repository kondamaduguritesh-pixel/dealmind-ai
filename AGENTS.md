# DealMind AI contributor instructions

## Product and architecture
- Build a sales intelligence product whose key differentiator is persistent, evidence-grounded Hindsight memory.
- Backend: Python, FastAPI, Pydantic. Structured CRM data belongs in Supabase; contextual memory belongs in Hindsight Cloud.
- Keep provider credentials on the server. Never commit real secrets.
- Keep customer and organization data isolated in every database and memory operation.

## Collaboration
- Inspect the existing code and shared API contract before making changes.
- Work in the module assigned by the team and avoid editing another owner's files.
- Coordinate changes to shared configuration, route registration, and API contracts.
- Prefer small, reviewable changes with clear error handling.
- Do not present mock provider behavior as a working production integration.

## API conventions
- Use versioned routes under `/api/v1` for product APIs.
- Validate request and response data with Pydantic schemas.
- Keep OpenAPI documentation accurate and document any contract changes in `docs/api-contracts.md`.
- Use ISO 8601 UTC timestamps and explicit currency codes.

