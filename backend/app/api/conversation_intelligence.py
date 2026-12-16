"""Evidence-grounded sales transcript analysis using the Groq provider."""

from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services.groq_transcript_analysis import (
    GroqTranscriptAnalysisError,
    analyze_transcript_with_groq,
)

router = APIRouter(prefix="/api/v1/conversations", tags=["conversation intelligence"])


class TranscriptAnalysisRequest(BaseModel):
    transcript: str = Field(min_length=20, max_length=30000, description="Sales conversation transcript")


class EvidenceFinding(BaseModel):
    text: str = Field(description="A concise finding grounded in the transcript")
    evidence: list[str] = Field(description="Verbatim transcript sentence(s) supporting this finding")
    certainty: Literal["explicit", "inferred"]


class SuggestedAction(BaseModel):
    action: str
    rationale: str
    evidence: list[str]
    certainty: Literal["explicit", "inferred"]


class TranscriptAnalysisResponse(BaseModel):
    summary: str
    customer_needs: list[EvidenceFinding]
    preferences: list[EvidenceFinding]
    objections_and_risks: list[EvidenceFinding]
    commitments: list[EvidenceFinding]
    next_steps: list[EvidenceFinding]
    budgets_and_pricing: list[EvidenceFinding]
    competitors: list[EvidenceFinding]
    buying_signals: list[EvidenceFinding]
    stakeholders: list[EvidenceFinding]
    technical_requirements: list[EvidenceFinding]
    security_requirements: list[EvidenceFinding]
    timelines: list[EvidenceFinding]
    purchase_intent: list[EvidenceFinding]
    risks_and_blockers: list[EvidenceFinding]
    unanswered_questions: list[EvidenceFinding]
    suggested_action: SuggestedAction


@router.post("/analyze", response_model=TranscriptAnalysisResponse)
def analyze_transcript(payload: TranscriptAnalysisRequest) -> TranscriptAnalysisResponse:
    """Analyze a transcript with Groq; provider failures surface as HTTP 503."""
    try:
        return analyze_transcript_with_groq(payload.transcript)
    except GroqTranscriptAnalysisError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
