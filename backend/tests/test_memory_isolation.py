"""Tests for organization/customer Hindsight memory isolation and deduplication."""

from types import SimpleNamespace

from app.services.memory.hindsight import HindsightMemoryService


class FakeHindsight:
    def __init__(self) -> None:
        self.banks: set[str] = set()
        self.documents: dict[tuple[str, str], str] = {}

    def create_bank(self, *, bank_id: str, **_: object) -> None:
        self.banks.add(bank_id)

    def retain(self, *, bank_id: str, document_id: str, content: str, **_: object) -> None:
        # Model an upsert: the same (bank_id, document_id) replaces content.
        self.documents[(bank_id, document_id)] = content

    def recall(self, *, bank_id: str, **_: object) -> SimpleNamespace:
        matching = [
            content
            for (stored_bank, _), content in self.documents.items()
            if stored_bank == bank_id
        ]
        return SimpleNamespace(
            results=[
                SimpleNamespace(type="observation", text=item) for item in matching
            ]
        )

    def close(self) -> None:
        pass


def _retain(
    service: HindsightMemoryService,
    organization: str,
    customer: str,
    conversation: str,
    text: str,
) -> str:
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

    first_bank = _retain(
        service, "org-a", "customer-a", "same-conversation", "Original transcript."
    )
    second_bank = _retain(
        service, "org-a", "customer-a", "same-conversation", "Updated retry transcript."
    )

    assert first_bank == second_bank
    assert len(fake.documents) == 1
    assert next(iter(fake.documents.values())).endswith("Updated retry transcript.")


def test_demo_repeated_retention_updates_same_document() -> None:
    fake = FakeHindsight()
    service = HindsightMemoryService(client=fake)  # type: ignore[arg-type]

    first_bank = service.retain(
        "Sarah Johnson",
        "NovaTech Solutions",
        "Original transcript with a $40,000 budget.",
        conversation_id="sarah-conversation-001",
    )
    second_bank = service.retain(
        "Sarah Johnson",
        "NovaTech Solutions",
        "Updated transcript with a $45,000 budget.",
        conversation_id="sarah-conversation-001",
    )

    assert first_bank == second_bank
    assert len(fake.documents) == 1
    stored_content = next(iter(fake.documents.values()))
    assert "$45,000" in stored_content
    assert "$40,000" not in stored_content


def test_demo_identical_transcript_reuses_document_id() -> None:
    fake = FakeHindsight()
    service = HindsightMemoryService(client=fake)  # type: ignore[arg-type]
    transcript = "Sarah discussed her annual budget."

    service.retain("Sarah", "NovaTech", transcript)
    service.retain("Sarah", "NovaTech", transcript)

    assert len(fake.documents) == 1


def test_demo_different_conversation_ids_create_separate_documents() -> None:
    fake = FakeHindsight()
    service = HindsightMemoryService(client=fake)  # type: ignore[arg-type]
    service.retain(
        "Sarah", "NovaTech", "First conversation.", conversation_id="conversation-001"
    )
    service.retain(
        "Sarah", "NovaTech", "Second conversation.", conversation_id="conversation-002"
    )

    assert len(fake.documents) == 2


def test_demo_memory_remains_isolated_between_customers() -> None:
    fake = FakeHindsight()
    service = HindsightMemoryService(client=fake)  # type: ignore[arg-type]

    service.retain(
        "Sarah", "NovaTech", "Sarah's budget is $40,000.", conversation_id="shared-id"
    )
    service.retain(
        "David", "BluePeak", "David's budget is $12,000.", conversation_id="shared-id"
    )

    assert len(fake.documents) == 2
    sarah_bank = service.customer_bank_id("Sarah", "NovaTech")
    david_bank = service.customer_bank_id("David", "BluePeak")
    assert sarah_bank != david_bank

    sarah_documents = [
        content for (bank, _), content in fake.documents.items() if bank == sarah_bank
    ]
    david_documents = [
        content for (bank, _), content in fake.documents.items() if bank == david_bank
    ]

    assert len(sarah_documents) == 1
    assert len(david_documents) == 1
    assert "$12,000" not in sarah_documents[0]
    assert "$40,000" not in david_documents[0]


def test_missing_memory_returns_no_private_evidence() -> None:
    service = HindsightMemoryService(client=FakeHindsight())  # type: ignore[arg-type]
    evidence = service.recall_crm_customer(
        organization_id="org-a",
        customer_id="empty-customer",
        customer_name="Empty",
        company="Synthetic Co",
        query="previous meeting",
    )
    assert evidence == []
