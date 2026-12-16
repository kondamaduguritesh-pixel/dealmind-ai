"""Route tests for customer-scoped history chat without external services."""

from uuid import UUID

from fastapi.testclient import TestClient

from app.api import crm
from app.main import app
from app.services.groq_transcript_analysis import GroqTranscriptAnalysisError
from app.services.supabase_crm import CRMContext, get_crm_context


def test_customer_chat_queries_only_selected_org_and_customer(monkeypatch) -> None:
    organization_id = UUID("11111111-1111-4111-8111-111111111111")
    customer_id = UUID("22222222-2222-4222-8222-222222222222")
    seen: list[tuple[str, dict[str, str]]] = []
    context = CRMContext(
        client=None, base_url="https://example.invalid", anon_key="synthetic", access_token="synthetic",
        user_id=UUID("33333333-3333-4333-8333-333333333333"), organization_id=organization_id,
    )  # type: ignore[arg-type]

    async def dependency_override():
        yield context

    async def fake_crm_request(_context, method, table, *, params=None, **_kwargs):
        assert _context.organization_id == organization_id
        seen.append((table, params or {}))
        if table == "customers":
            assert params["id"] == f"eq.{customer_id}"
            return [{"id": str(customer_id), "name": "Synthetic Customer", "company": "Example Co"}]
        if table == "conversations":
            return [{
                "id": "44444444-4444-4444-8444-444444444444", "subject": "Budget review",
                "occurred_at": "2026-12-15T00:00:00Z", "summary": "Budget discussed.",
                "analysis": {"budgets_and_pricing": [{"evidence": ["Approved budget is $40,000."]}]},
            }]
        if table == "deals":
            return [{"id": "55555555-5555-4555-8555-555555555555", "title": "Synthetic deal", "stage": "proposal", "status": "open", "value": 40000, "currency_code": "USD", "probability_percent": 30, "expected_close_date": "2027-01-15"}]
        raise AssertionError(f"Unexpected CRM table {table}")

    def fake_recall(args, query):
        assert args["organization_id"] == str(organization_id)
        assert args["customer_id"] == str(customer_id)
        return []

    def fake_answer(*, question, history, evidence):
        source = next(item for item in evidence if item["source_id"].startswith("conversation:"))
        assert "Approved budget is $40,000." in source["text"]
        return {
            "facts": [{"text": "The recorded budget is $40,000.", "source_id": source["source_id"], "evidence_quote": "Approved budget is $40,000."}],
            "recommendations": [], "unknowns": [], "evidence": [source],
        }

    monkeypatch.setattr(crm, "crm_request", fake_crm_request)
    monkeypatch.setattr(crm, "_recall_crm_customer", fake_recall)
    monkeypatch.setattr(crm, "answer_customer_history_question", fake_answer)
    previous_overrides = app.dependency_overrides.copy()
    app.dependency_overrides[get_crm_context] = dependency_override
    try:
        with TestClient(app) as client:
            response = client.post(
                f"/api/v1/customers/{customer_id}/chat",
                json={"question": "What is the budget?", "history": []},
            )
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous_overrides)

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["customer_id"] == str(customer_id)
    assert payload["facts"][0]["evidence_quote"] == "Approved budget is $40,000."
    assert payload["evidence"][0]["kind"] == "conversation"
    for table, params in seen:
        if table in {"customers", "conversations", "deals"}:
            assert params["organization_id"] == f"eq.{organization_id}"
        if table in {"conversations", "deals"}:
            assert params["customer_id"] == f"eq.{customer_id}"


def test_transcript_is_persisted_before_groq_failure(monkeypatch) -> None:
    organization_id = UUID("11111111-1111-4111-8111-111111111111")
    customer_id = UUID("22222222-2222-4222-8222-222222222222")
    context = CRMContext(
        client=None, base_url="https://example.invalid", anon_key="synthetic", access_token="synthetic",
        user_id=UUID("33333333-3333-4333-8333-333333333333"), organization_id=organization_id,
    )  # type: ignore[arg-type]
    writes: list[str] = []

    async def dependency_override():
        yield context

    async def fake_crm_request(_context, method, table, *, params=None, body=None, **_kwargs):
        if method == "GET" and table == "customers":
            return [{"id": str(customer_id), "name": "Synthetic Customer", "company": "Example Co"}]
        if method == "POST" and table == "conversations":
            writes.append("transcript-saved")
            return [{
                "id": "44444444-4444-4444-8444-444444444444", "organization_id": str(organization_id),
                "customer_id": str(customer_id), "channel": "meeting", "occurred_at": "2026-12-16T00:00:00Z",
                "transcript": body["transcript"], "summary": None, "analysis": {}, "subject": None,
                "participants": [], "deal_id": None, "source_uri": None, "external_id": body["external_id"],
                "created_at": "2026-12-16T00:00:00Z", "updated_at": "2026-12-16T00:00:00Z",
            }]
        raise AssertionError(f"Unexpected CRM operation {method} {table}")

    def fail_analysis(_transcript):
        assert writes == ["transcript-saved"]
        raise GroqTranscriptAnalysisError("synthetic provider outage")

    monkeypatch.setattr(crm, "crm_request", fake_crm_request)
    monkeypatch.setattr(crm, "analyze_transcript_with_groq", fail_analysis)
    previous_overrides = app.dependency_overrides.copy()
    app.dependency_overrides[get_crm_context] = dependency_override
    try:
        with TestClient(app) as client:
            response = client.post(
                f"/api/v1/customers/{customer_id}/conversations",
                json={
                    "channel": "meeting", "occurred_at": "2026-12-16T00:00:00Z",
                    "transcript": "Synthetic transcript remains saved when Groq is unavailable.",
                    "external_id": "synthetic-idempotency-key",
                },
            )
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous_overrides)

    assert response.status_code == 503
    error = response.json()["detail"]
    assert error["code"] == "transcript_analysis_failed"
    assert error["crm_saved"] is True
    assert error["conversation"]["transcript"] == "Synthetic transcript remains saved when Groq is unavailable."
