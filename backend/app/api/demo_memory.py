import hashlib
import os
import re
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from hindsight_client import Hindsight
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/v1/demo", tags=["demo memory"])


class ConversationInput(BaseModel):
    customer_name: str = Field(min_length=1, max_length=120)
    company: str = Field(min_length=1, max_length=160)
    transcript: str = Field(min_length=20, max_length=30000)


class MeetingBriefInput(BaseModel):
    customer_name: str = Field(min_length=1, max_length=120)
    company: str = Field(min_length=1, max_length=160)
    question: str = Field(
        default="Prepare me for my next meeting. What should I know and discuss?",
        min_length=5,
        max_length=1000,
    )


def get_hindsight_client() -> Hindsight:
    api_key = os.getenv("HINDSIGHT_API_KEY")
    if not api_key:
        raise HTTPException(status_code=503, detail="Hindsight is not configured on the backend.")
    return Hindsight(
        base_url=os.getenv("HINDSIGHT_BASE_URL", "https://api.hindsight.vectorize.io"),
        api_key=api_key,
        timeout=30.0,
    )


def get_customer_bank_id(customer_name: str, company: str) -> str:
    organization_id = os.getenv("HINDSIGHT_ORGANIZATION_ID", "dealmind-demo-org")
    organization_slug = re.sub(r"[^a-z0-9-]+", "-", organization_id.lower()).strip("-")[:24] or "demo-org"
    identity = f"{organization_id}|{company.strip().lower()}|{customer_name.strip().lower()}"
    digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:12]
    return f"dealmind-{organization_slug}-{digest}"


def ensure_customer_bank(client: Hindsight, bank_id: str, customer_name: str, company: str) -> None:
    # The SDK's create_bank is an idempotent PUT (create or update), so this
    # safely ensures the customer bank exists without a separate lookup call.
    client.create_bank(
        bank_id=bank_id,
        name=f"DealMind customer memory - {customer_name} - {company}",
        mission="Store and retrieve only this customer's sales interaction history.",
        background=f"Dedicated customer memory for {customer_name} at {company} in the configured DealMind demo organization.",
    )


@router.post("/conversations", status_code=201)
def retain_demo_conversation(payload: ConversationInput) -> dict[str, str]:
    """Retain a synthetic sales conversation for the hackathon memory demo."""
    client = get_hindsight_client()
    bank_id = get_customer_bank_id(payload.customer_name, payload.company)
    try:
        ensure_customer_bank(client, bank_id, payload.customer_name, payload.company)
        client.retain(
            bank_id=bank_id,
            content=(
                f"Customer: {payload.customer_name}\n"
                f"Company: {payload.company}\n"
                f"Conversation transcript:\n{payload.transcript}"
            ),
            context="DealMind sales conversation; use as customer-specific historical evidence.",
            document_id=f"demo-conversation-{uuid4().hex}",
            retain_async=False,
        )
        return {
            "status": "retained",
            "bank_id": bank_id,
            "message": "Conversation sent to Hindsight for memory processing.",
        }
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Hindsight could not retain this conversation.") from exc
    finally:
        client.close()


@router.post("/meeting-brief")
def create_demo_meeting_brief(payload: MeetingBriefInput) -> dict[str, object]:
    """Recall customer history and ask Hindsight to synthesize a meeting brief."""
    client = get_hindsight_client()
    bank_id = get_customer_bank_id(payload.customer_name, payload.company)
    query = (
        f"For {payload.customer_name} at {payload.company}: {payload.question} "
        "Use only details supported by the stored history. Identify unknowns instead of guessing."
    )
    try:
        recalled = client.recall(bank_id=bank_id, query=query, budget="mid", max_tokens=2500)
        reflection = client.reflect(
            bank_id=bank_id,
            query=query,
            context="Prepare a concise sales meeting brief grounded in this customer's prior conversations.",
        )
        memories = [
            {"type": getattr(item, "type", "unknown"), "text": item.text}
            for item in recalled.results
        ]
        return {
            "customer_name": payload.customer_name,
            "company": payload.company,
            "brief": reflection.text,
            "recalled_memories": memories,
            "bank_id": bank_id,
        }
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Hindsight could not prepare the meeting brief.") from exc
    finally:
        client.close()
