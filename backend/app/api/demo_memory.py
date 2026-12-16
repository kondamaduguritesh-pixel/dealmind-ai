from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services.memory import HindsightMemoryService

router = APIRouter(prefix="/api/v1/demo", tags=["demo memory"])


class ConversationInput(BaseModel):
    customer_name: str = Field(min_length=1, max_length=120)
    company: str = Field(min_length=1, max_length=160)
    transcript: str = Field(min_length=20, max_length=30000)
    # Reuse this value when retrying or revising the same conversation.
    # Optional to preserve compatibility with existing frontend clients.
    conversation_id: str | None = Field(default=None, min_length=1, max_length=128)


class MeetingBriefInput(BaseModel):
    customer_name: str = Field(min_length=1, max_length=120)
    company: str = Field(min_length=1, max_length=160)
    question: str = Field(
        default="Prepare me for my next meeting. What should I know and discuss?",
        min_length=5,
        max_length=1000,
    )


def get_hindsight_service() -> HindsightMemoryService:
    try:
        return HindsightMemoryService()
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/conversations", status_code=201)
def retain_demo_conversation(payload: ConversationInput) -> dict[str, str]:
    """Retain or update a synthetic sales conversation in Hindsight."""
    service = get_hindsight_service()
    try:
        bank_id = service.retain(
            payload.customer_name,
            payload.company,
            payload.transcript,
            conversation_id=payload.conversation_id,
        )
        return {
            "status": "retained",
            "bank_id": bank_id,
            "message": "Conversation sent to Hindsight for memory processing.",
        }
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail="Hindsight could not retain this conversation.",
        ) from exc
    finally:
        service.close()


@router.post("/meeting-brief")
def create_demo_meeting_brief(payload: MeetingBriefInput) -> dict[str, object]:
    """Recall customer history and ask Hindsight to synthesize a meeting brief."""
    service = get_hindsight_service()
    bank_id = service.customer_bank_id(payload.customer_name, payload.company)
    query = (
        f"For {payload.customer_name} at {payload.company}: {payload.question} "
        "Use only details supported by the stored history. Identify unknowns instead of guessing."
    )
    try:
        memories = service.recall(payload.customer_name, payload.company, query)
        brief = service.reflect(payload.customer_name, payload.company, query)
        return {
            "customer_name": payload.customer_name,
            "company": payload.company,
            "brief": brief,
            "recalled_memories": [
                {"type": evidence.type, "text": evidence.text} for evidence in memories
            ],
            "bank_id": bank_id,
        }
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail="Hindsight could not prepare the meeting brief.",
        ) from exc
    finally:
        service.close()
