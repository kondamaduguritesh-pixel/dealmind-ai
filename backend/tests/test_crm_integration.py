"""Live CRM integration checks; these tests never mock Supabase responses.

To run the live cases, configure SUPABASE_URL, SUPABASE_ANON_KEY,
HINDSIGHT_API_KEY, CRM_TEST_USER_A_TOKEN, CRM_TEST_USER_B_TOKEN,
CRM_TEST_ORG_A_ID, and CRM_TEST_ORG_B_ID in the local test environment.
The two synthetic users must belong to their respective organizations.
"""

import os
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app


@pytest.fixture(scope="module")
def client() -> TestClient:
    return TestClient(app)


def _live_configured(*, require_hindsight: bool = False) -> bool:
    required = [
        settings.supabase_url,
        settings.supabase_anon_key,
        os.getenv("CRM_TEST_USER_A_TOKEN"),
        os.getenv("CRM_TEST_USER_B_TOKEN"),
        os.getenv("CRM_TEST_ORG_A_ID"),
        os.getenv("CRM_TEST_ORG_B_ID"),
    ]
    if require_hindsight:
        required.append(os.getenv("HINDSIGHT_API_KEY"))
    return all(required)


def _skip_if_supabase_unreachable(response: httpx.Response) -> None:
    if response.status_code == 503 and response.json().get("detail") == "Supabase Auth could not be reached.":
        pytest.skip("Supabase Auth is unreachable from this environment; live assertions were not run.")


def test_customer_routes_require_authentication(client: TestClient) -> None:
    response = client.get("/api/v1/customers")
    assert response.status_code == 401


@pytest.mark.integration
def test_invalid_supabase_token_is_rejected(client: TestClient) -> None:
    if not settings.supabase_url or not settings.supabase_anon_key:
        pytest.skip("Configure SUPABASE_URL and SUPABASE_ANON_KEY for live Auth checks.")
    response = client.get(
        "/api/v1/customers",
        headers={"Authorization": "Bearer invalid-test-token"},
    )
    _skip_if_supabase_unreachable(response)
    assert response.status_code == 401


@pytest.mark.integration
def test_live_crm_rls_and_hindsight_round_trip(client: TestClient) -> None:
    if not _live_configured(require_hindsight=True):
        pytest.skip("Configure live Supabase, two synthetic member tokens, org IDs, and Hindsight.")

    base_url = settings.supabase_url.rstrip("/")
    anon_key = settings.supabase_anon_key
    token_a = os.environ["CRM_TEST_USER_A_TOKEN"]
    token_b = os.environ["CRM_TEST_USER_B_TOKEN"]
    org_a = os.environ["CRM_TEST_ORG_A_ID"]
    org_b = os.environ["CRM_TEST_ORG_B_ID"]
    assert org_a != org_b, "RLS integration requires two distinct organizations."
    headers_a = {"Authorization": f"Bearer {token_a}", "X-Organization-ID": org_a}
    headers_b = {"Authorization": f"Bearer {token_b}", "X-Organization-ID": org_b}
    tag = uuid4().hex[:12]

    created_customer = client.post(
        "/api/v1/customers",
        headers=headers_a,
        json={
            "name": f"Synthetic CRM test {tag}",
            "company": "Test Example",
            "external_id": f"crm-test-customer-{tag}",
        },
    )
    _skip_if_supabase_unreachable(created_customer)
    assert created_customer.status_code == 201, created_customer.text
    customer = created_customer.json()
    assert customer["organization_id"] == org_a

    created_deal = client.post(
        "/api/v1/deals",
        headers=headers_a,
        json={
            "customer_id": customer["id"],
            "owner_user_id": None,
            "title": f"Synthetic CRM test deal {tag}",
            "value": 1234.50,
            "currency_code": "USD",
            "expected_close_date": "2027-12-31",
            "external_id": f"crm-test-deal-{tag}",
        },
    )
    assert created_deal.status_code == 201, created_deal.text
    deal = created_deal.json()
    assert deal["organization_id"] == org_a
    assert deal["expected_close_date"] == "2027-12-31"
    assert isinstance(deal["value"], (int, float))

    updated_customer = client.patch(
        f"/api/v1/customers/{customer['id']}",
        headers=headers_a,
        json={"notes": "owner update permitted"},
    )
    assert updated_customer.status_code == 200, updated_customer.text
    assert updated_customer.json()["notes"] == "owner update permitted"

    updated_deal = client.patch(
        f"/api/v1/deals/{deal['id']}",
        headers=headers_a,
        json={"stage": "discovery"},
    )
    assert updated_deal.status_code == 200, updated_deal.text
    assert updated_deal.json()["stage"] == "discovery"

    transcript = (
        f"Synthetic CRM test reference {tag}. The customer needs single sign-on. "
        "The buyer will send the security questionnaire by Friday."
    )
    created_conversation = client.post(
        f"/api/v1/customers/{customer['id']}/conversations",
        headers=headers_a,
        json={
            "deal_id": deal["id"],
            "channel": "meeting",
            "occurred_at": "2026-12-16T10:00:00Z",
            "transcript": transcript,
            "external_id": f"crm-test-conversation-{tag}",
        },
    )
    assert created_conversation.status_code == 201, created_conversation.text
    conversation_result = created_conversation.json()
    assert conversation_result["conversation"]["organization_id"] == org_a
    assert conversation_result["memory"]["status"] == "retained"
    conversation_id = conversation_result["conversation"]["id"]

    updated_conversation = client.patch(
        f"/api/v1/customers/{customer['id']}/conversations/{conversation_id}",
        headers=headers_a,
        json={"subject": "Synthetic CRM test follow-up"},
    )
    assert updated_conversation.status_code == 200, updated_conversation.text
    assert updated_conversation.json()["subject"] == "Synthetic CRM test follow-up"

    profile = client.get(f"/api/v1/customers/{customer['id']}", headers=headers_a)
    assert profile.status_code == 200, profile.text
    assert any(item["id"] == deal["id"] for item in profile.json()["deals"])
    assert any(
        item["id"] == conversation_result["conversation"]["id"]
        for item in profile.json()["conversations"]
    )

    brief = client.post(
        f"/api/v1/customers/{customer['id']}/brief",
        headers=headers_a,
        json={"question": f"What is the synthetic CRM test reference {tag}?"},
    )
    assert brief.status_code == 200, brief.text
    assert brief.json()["recalled_memories"]

    # The selector is not authorization: a member of B cannot select A.
    denied_selector = client.get(
        "/api/v1/customers",
        headers={"Authorization": f"Bearer {token_b}", "X-Organization-ID": org_a},
    )
    assert denied_selector.status_code == 403

    # The API hides A's customer from B even when B asks for its exact ID.
    hidden_customer = client.get(f"/api/v1/customers/{customer['id']}", headers=headers_b)
    assert hidden_customer.status_code == 404

    customer_b_response = client.post(
        "/api/v1/customers",
        headers=headers_b,
        json={
            "name": f"Synthetic CRM test B {tag}",
            "company": "Test Example",
            "external_id": f"crm-test-customer-b-{tag}",
        },
    )
    assert customer_b_response.status_code == 201, customer_b_response.text
    customer_b = customer_b_response.json()
    assert customer_b["organization_id"] == org_b
    hidden_customer_b = client.get(f"/api/v1/customers/{customer_b['id']}", headers=headers_a)
    assert hidden_customer_b.status_code == 404

    # PostgREST must also hide the other organization's deal and conversation.
    with httpx.Client(timeout=20.0) as supabase:
        hidden_deal = supabase.get(
            f"{base_url}/rest/v1/deals",
            headers={"apikey": anon_key, "Authorization": f"Bearer {token_b}"},
            params={"select": "id", "id": f"eq.{deal['id']}"},
        )
        assert hidden_deal.status_code == 200
        assert hidden_deal.json() == []
        hidden_conversation = supabase.get(
            f"{base_url}/rest/v1/conversations",
            headers={"apikey": anon_key, "Authorization": f"Bearer {token_b}"},
            params={"select": "id", "id": f"eq.{conversation_id}"},
        )
        assert hidden_conversation.status_code == 200
        assert hidden_conversation.json() == []

    # Verify RLS directly through PostgREST with B's token (never service_role).
    postgrest_headers_b = {
        "apikey": anon_key,
        "Authorization": f"Bearer {token_b}",
        "Prefer": "return=representation",
        "Content-Type": "application/json",
    }
    verify_headers_a = {"apikey": anon_key, "Authorization": f"Bearer {token_a}"}
    with httpx.Client(timeout=20.0) as supabase:
        update_attempt = supabase.patch(
            f"{base_url}/rest/v1/customers",
            headers=postgrest_headers_b,
            params={"id": f"eq.{customer['id']}"},
            json={"notes": "cross-organization update must not apply"},
        )
        assert update_attempt.is_success
        assert update_attempt.json() == []

        delete_attempt = supabase.delete(
            f"{base_url}/rest/v1/customers",
            headers=postgrest_headers_b,
            params={"id": f"eq.{customer['id']}"},
        )
        assert delete_attempt.status_code >= 400

        update_b_from_a = supabase.patch(
            f"{base_url}/rest/v1/customers",
            headers={**verify_headers_a, "Prefer": "return=representation", "Content-Type": "application/json"},
            params={"id": f"eq.{customer_b['id']}"},
            json={"notes": "cross-organization update must not apply"},
        )
        assert update_b_from_a.is_success
        assert update_b_from_a.json() == []

        delete_b_from_a = supabase.delete(
            f"{base_url}/rest/v1/customers",
            headers=verify_headers_a,
            params={"id": f"eq.{customer_b['id']}"},
        )
        assert delete_b_from_a.status_code >= 400

        verify_owner_record = supabase.get(
            f"{base_url}/rest/v1/customers",
            headers=verify_headers_a,
            params={"select": "id,notes", "id": f"eq.{customer['id']}"},
        )
        assert verify_owner_record.status_code == 200
        assert verify_owner_record.json()[0]["notes"] == "owner update permitted"

        verify_b_record = supabase.get(
            f"{base_url}/rest/v1/customers",
            headers={"apikey": anon_key, "Authorization": f"Bearer {token_b}"},
            params={"select": "id,notes", "id": f"eq.{customer_b['id']}"},
        )
        assert verify_b_record.status_code == 200
        assert verify_b_record.json()[0]["notes"] is None

        update_deal_attempt = supabase.patch(
            f"{base_url}/rest/v1/deals",
            headers=postgrest_headers_b,
            params={"id": f"eq.{deal['id']}"},
            json={"title": "cross-organization update must not apply"},
        )
        assert update_deal_attempt.is_success
        assert update_deal_attempt.json() == []

        update_conversation_attempt = supabase.patch(
            f"{base_url}/rest/v1/conversations",
            headers=postgrest_headers_b,
            params={"id": f"eq.{conversation_id}"},
            json={"subject": "cross-organization update must not apply"},
        )
        assert update_conversation_attempt.is_success
        assert update_conversation_attempt.json() == []

    deleted_deal = client.delete(f"/api/v1/deals/{deal['id']}", headers=headers_a)
    assert deleted_deal.status_code == 200, deleted_deal.text
    assert deleted_deal.json()["deleted_at"] is not None
    active_deals = client.get("/api/v1/deals", headers=headers_a)
    assert active_deals.status_code == 200, active_deals.text
    assert all(item["id"] != deal["id"] for item in active_deals.json()["items"])
