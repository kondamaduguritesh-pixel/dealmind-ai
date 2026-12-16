# Hindsight Cloud deployment

Set these variables in the backend environment (for local development, use `backend/.env`):

- `HINDSIGHT_API_KEY`: secret API key created in Hindsight Cloud. Keep it server-side; never expose it through frontend configuration.
- `HINDSIGHT_BASE_URL`: Hindsight API endpoint, normally `https://api.hindsight.vectorize.io`.
- `HINDSIGHT_ORGANIZATION_ID`: fixed organization identifier for this demo deployment. Customer banks are derived within this configured organization.

In Hindsight Cloud, create or select the organization for the demo, generate an API key with access to its memory banks, and set the organization identifier and API endpoint in the backend environment. Restart/redeploy the backend after setting the values. The demo endpoints remain for synthetic data only and do not provide authentication or multi-organization access control.

The backend service is `app.services.memory.HindsightMemoryService`. It exposes `retain(customer_name, company, transcript)`, `recall(customer_name, company, query)`, and `reflect(customer_name, company, query)`. The demo routes call this service; recall results are returned as `recalled_memories` for evidence display.
