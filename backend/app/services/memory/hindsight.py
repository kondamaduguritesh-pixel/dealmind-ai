"""Hindsight Cloud operations for the fixed-organization demo workflow."""

import hashlib
import os
import re
from dataclasses import dataclass

from hindsight_client import Hindsight


@dataclass(frozen=True)
class MemoryEvidence:
    """A recalled memory formatted for API/UI evidence display."""

    type: str
    text: str


class HindsightMemoryService:
    """Retain, recall, and reflect over customer-isolated Hindsight banks."""

    def __init__(self, client: Hindsight | None = None) -> None:
        api_key = os.getenv("HINDSIGHT_API_KEY")
        if client is None and not api_key:
            raise RuntimeError("Hindsight is not configured on the backend.")

        self.organization_id = os.getenv(
            "HINDSIGHT_ORGANIZATION_ID", "dealmind-demo-org"
        )
        self.client = client or Hindsight(
            base_url=os.getenv(
                "HINDSIGHT_BASE_URL", "https://api.hindsight.vectorize.io"
            ),
            api_key=api_key,
            timeout=30.0,
        )

    def close(self) -> None:
        self.client.close()

    def customer_bank_id(self, customer_name: str, company: str) -> str:
        organization_slug = (
            re.sub(r"[^a-z0-9-]+", "-", self.organization_id.lower()).strip("-")[:24]
            or "demo-org"
        )
        identity = (
            f"{self.organization_id}|{company.strip().lower()}|"
            f"{customer_name.strip().lower()}"
        )
        digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:12]
        return f"dealmind-{organization_slug}-{digest}"

    def demo_conversation_document_id(
        self,
        customer_name: str,
        company: str,
        transcript: str,
        conversation_id: str | None = None,
    ) -> str:
        """Return a stable document ID for retries/updates of one demo conversation.

        Callers should send the same conversation_id when retrying or revising
        the same conversation. If omitted, identical normalized transcript
        submissions for the same customer resolve to the same document ID.
        """
        customer_identity = (
            f"{self.organization_id}|{company.strip().lower()}|"
            f"{customer_name.strip().lower()}|"
        )
        stable_key = conversation_id or hashlib.sha256(
            " ".join(transcript.split()).encode("utf-8")
        ).hexdigest()
        digest = hashlib.sha256(
            f"{customer_identity}{stable_key}".encode("utf-8")
        ).hexdigest()[:32]
        return f"demo-conversation-{digest}"

    def retain(
        self,
        customer_name: str,
        company: str,
        transcript: str,
        conversation_id: str | None = None,
    ) -> str:
        """Retain or update one conversation in the customer's memory bank.

        Reusing conversation_id reuses the Hindsight document_id. This relies
        on Hindsight's retain operation replacing/upserting content for an
        existing document_id, matching the behavior tested by the CRM path.
        """
        bank_id = self.customer_bank_id(customer_name, company)
        self.client.create_bank(
            bank_id=bank_id,
            name=f"DealMind customer memory - {customer_name} - {company}",
            mission="Store and retrieve only this customer's sales interaction history.",
            background=(
                f"Dedicated customer memory for {customer_name} at {company} in the "
                "configured DealMind demo organization."
            ),
        )
        document_id = self.demo_conversation_document_id(
            customer_name, company, transcript, conversation_id
        )
        self.client.retain(
            bank_id=bank_id,
            content=(
                f"Customer: {customer_name}\n"
                f"Company: {company}\n"
                f"Conversation ID: {conversation_id or 'transcript-fingerprint'}\n"
                f"Conversation transcript:\n{transcript}"
            ),
            context="DealMind sales conversation; use as customer-specific historical evidence.",
            document_id=document_id,
            retain_async=False,
        )
        return bank_id

    def retain_crm_conversation(
        self,
        *,
        organization_id: str,
        customer_id: str,
        conversation_id: str,
        customer_name: str,
        company: str,
        transcript: str,
    ) -> str:
        """Retain authenticated CRM context in a bank unique to org/customer IDs."""
        bank_id = self.ensure_crm_customer_bank(
            organization_id, customer_id, customer_name, company
        )
        self.client.retain(
            bank_id=bank_id,
            content=(
                f"Organization: {organization_id}\n"
                f"Customer: {customer_name} ({customer_id})\n"
                f"Company: {company}\n"
                f"Conversation ID: {conversation_id}\n"
                f"Conversation transcript:\n{transcript}"
            ),
            context="Authenticated DealMind CRM conversation; preserve customer-specific historical evidence.",
            document_id=f"crm-conversation-{conversation_id}",
            retain_async=False,
        )
        return bank_id

    def ensure_crm_customer_bank(
        self, organization_id: str, customer_id: str, customer_name: str, company: str
    ) -> str:
        """Create or update the stable bank dedicated to one org/customer pair."""
        identity = f"{organization_id}|{customer_id}"
        digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:32]
        bank_id = f"dealmind-crm-{digest}"
        self.client.create_bank(
            bank_id=bank_id,
            name=f"DealMind CRM customer memory - {customer_name} - {company}",
            mission="Store and retrieve only this customer's sales interaction history in this organization.",
            background=(
                f"Customer {customer_id} at {company}, organization {organization_id}. "
                "Use only interactions from this customer's organization-scoped CRM history."
            ),
        )
        return bank_id

    def recall_crm_customer(
        self,
        *,
        organization_id: str,
        customer_id: str,
        customer_name: str,
        company: str,
        query: str,
    ) -> list[MemoryEvidence]:
        """Recall evidence from the caller's organization/customer bank."""
        bank_id = self.ensure_crm_customer_bank(
            organization_id, customer_id, customer_name, company
        )
        result = self.client.recall(
            bank_id=bank_id, query=query, budget="mid", max_tokens=2500
        )
        return [
            MemoryEvidence(type=getattr(item, "type", "unknown"), text=item.text)
            for item in result.results
        ]

    def reflect_crm_customer(
        self,
        *,
        organization_id: str,
        customer_id: str,
        customer_name: str,
        company: str,
        query: str,
    ) -> str:
        """Generate a CRM meeting brief using only this org/customer bank."""
        bank_id = self.ensure_crm_customer_bank(
            organization_id, customer_id, customer_name, company
        )
        result = self.client.reflect(
            bank_id=bank_id,
            query=query,
            context="Prepare a concise sales meeting brief grounded only in this customer's prior interactions.",
        )
        return result.text

    def recall(
        self, customer_name: str, company: str, query: str
    ) -> list[MemoryEvidence]:
        """Return recalled customer memories in a UI-friendly evidence shape."""
        bank_id = self.customer_bank_id(customer_name, company)
        result = self.client.recall(
            bank_id=bank_id, query=query, budget="mid", max_tokens=2500
        )
        return [
            MemoryEvidence(type=getattr(item, "type", "unknown"), text=item.text)
            for item in result.results
        ]

    def reflect(self, customer_name: str, company: str, query: str) -> str:
        """Synthesize a concise answer grounded in the customer's bank."""
        bank_id = self.customer_bank_id(customer_name, company)
        result = self.client.reflect(
            bank_id=bank_id,
            query=query,
            context="Prepare a concise sales meeting brief grounded in this customer's prior conversations.",
        )
        return result.text
