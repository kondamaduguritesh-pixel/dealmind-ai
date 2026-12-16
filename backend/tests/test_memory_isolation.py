"""Synthetic tests for organization/customer Hindsight memory isolation."""

from types import SimpleNamespace

from app.services.memory.hindsight import HindsightMemoryService


class FakeHindsight:
    def __init__(self) -> None:
        self.banks: set[str] = set()
        self.documents: dict[tuple[str, str], str] = {}

    def create_bank(self, *, bank_id: str, **_: object) -> None:
        self.banks.add(bank_id)

    def retain(self, *, bank_id: str, document_id: str, content: str, **_: object) -> None:
        self.documents[(bank_id, document_id)] = content

    def recall(self, *, bank_id: str, **_: object) -> SimpleNamespace:
        matching = [content for (stored_bank, _), content in self.documents.items() if stored_bank == bank_id]
        return SimpleNamespace(results=[SimpleNamespace(type="observation", text=item) for item in matching])

    def close(self) -> None:
        pass


def _retain(service: HindsightMemoryService, organization: str, customer: str, conversation: str, text: str) -> str:
    return service.retain_crm_conversation(
        organization_id=organization,
        customer_id=customer,
        conversation_id=conversation,
        customer_name=f"Customer {customer}",
        company="Synthetic Co",
        transcript=text,
    )


def test_memory_is_isolated_between_customers_and_organizations() -> None:
    fake = FakeHindsight()
    service = HindsightMemoryService(client=fake)  # type: ignore[arg-type]
    bank_a = _retain(service, "org-a", "customer-a", "conversation-a", "A private budget is 10.")
    bank_b = _retain(service, "org-a", "customer-b", "conversation-b", "B private budget is 20.")
    bank_c = _retain(service, "org-b", "customer-c", "conversation-c", "C private budget is 30.")

    assert len({bank_a, bank_b, bank_c}) == 3
    recall_a = service.recall_crm_customer(
        organization_id="org-a", customer_id="customer-a", customer_name="Customer A",
        company="Synthetic Co", query="budget",
    )
    recall_b = service.recall_crm_customer(
        organization_id="org-a", customer_id="customer-b", customer_name="Customer B",
        company="Synthetic Co", query="budget",
    )
    recall_c = service.recall_crm_customer(
        organization_id="org-b", customer_id="customer-c", customer_name="Customer C",
        company="Synthetic Co", query="budget",
    )

    assert len(recall_a) == len(recall_b) == len(recall_c) == 1
    assert "A private budget" in recall_a[0].text
    assert "B private budget" in recall_b[0].text
    assert "C private budget" in recall_c[0].text
    assert "B private budget" not in recall_a[0].text
    assert "C private budget" not in recall_a[0].text


def test_repeating_retention_upserts_the_same_conversation_document() -> None:
    fake = FakeHindsight()
    service = HindsightMemoryService(client=fake)  # type: ignore[arg-type]

    first_bank = _retain(service, "org-a", "customer-a", "same-conversation", "Original transcript.")
    second_bank = _retain(service, "org-a", "customer-a", "same-conversation", "Updated retry transcript.")

    assert first_bank == second_bank
    assert len(fake.documents) == 1
    assert next(iter(fake.documents.values())).endswith("Updated retry transcript.")


def test_missing_memory_returns_no_private_evidence() -> None:
    service = HindsightMemoryService(client=FakeHindsight())  # type: ignore[arg-type]
    evidence = service.recall_crm_customer(
        organization_id="org-a", customer_id="empty-customer", customer_name="Empty",
        company="Synthetic Co", query="previous meeting",
    )
    assert evidence == []
