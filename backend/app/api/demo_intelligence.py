"""Combined synthetic transcript analysis and Hindsight memory workflow."""

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

from app.api.conversation_intelligence import (
    TranscriptAnalysisRequest,
    TranscriptAnalysisResponse,
    analyze_transcript,
)
from app.api.demo_memory import ConversationInput, retain_demo_conversation

router = APIRouter(prefix="/api/v1/demo/intelligence", tags=["demo intelligence workflow"])


class MemoryReceipt(BaseModel):
    status: Literal["retained"]
    bank_id: str
    message: str


class AnalyzeAndRememberResponse(BaseModel):
    analysis: TranscriptAnalysisResponse
    memory: MemoryReceipt


@router.post("/conversations", status_code=201, response_model=AnalyzeAndRememberResponse)
def analyze_and_remember(payload: ConversationInput) -> AnalyzeAndRememberResponse:
    """Analyze a synthetic sales transcript and retain it in customer-specific Hindsight memory."""
    analysis = analyze_transcript(TranscriptAnalysisRequest(transcript=payload.transcript))
    receipt = retain_demo_conversation(payload)
    return AnalyzeAndRememberResponse(analysis=analysis, memory=MemoryReceipt(**receipt))
