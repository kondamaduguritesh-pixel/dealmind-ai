"""Evidence-grounded sales transcript analysis without external providers."""

import re
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field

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
    suggested_action: SuggestedAction


def _sentences(transcript: str) -> list[str]:
    # Keep each evidence quote verbatim; split only at likely sentence boundaries.
    return [part.strip() for part in re.split(r"(?<=[.!?])\s+|\r?\n+", transcript) if part.strip()]


def _findings(sentences: list[str], pattern: str) -> list[EvidenceFinding]:
    return [EvidenceFinding(text=s, evidence=[s], certainty="explicit") for s in sentences if re.search(pattern, s, re.I)]


@router.post("/analyze", response_model=TranscriptAnalysisResponse)
def analyze_transcript(payload: TranscriptAnalysisRequest) -> TranscriptAnalysisResponse:
    """Analyze a transcript with local phrase matching; no provider or CRM is called."""
    sentences = _sentences(payload.transcript)
    needs = _findings(sentences, r"\b(need|needs|require|looking for|must have|priority|goal|want to)\b")
    preferences = _findings(sentences, r"\b(prefers?|preferences?|would like|ideally|favor|favour)\b")
    objections = _findings(sentences, r"\b(but|however|concern|objection|risk|budget|price|expensive|uncertain|not sure|can't|cannot|unable|delay|blocker|approval)\b")
    commitments = _findings(sentences, r"\b(I will|we will|I'll|we'll|committed to|agree to|promise|send you|schedule|book)\b")
    next_steps = _findings(sentences, r"\b(next step|follow up|follow-up|by (?:Monday|Tuesday|Wednesday|Thursday|Friday|\d)|before (?:the|next)|send|share|provide|review|meet again|demo)\b")

    if objections:
        evidence = objections[0].evidence
        action = SuggestedAction(
            action="Address the stated objection and confirm what would resolve it.",
            rationale="The transcript contains an explicit concern or risk; clarify its impact and resolution before advancing.",
            evidence=evidence,
            certainty="inferred",
        )
    elif next_steps:
        evidence = next_steps[0].evidence
        action = SuggestedAction(
            action="Complete the stated follow-up and confirm the next decision point.",
            rationale="A follow-up or next step is mentioned in the transcript.",
            evidence=evidence,
            certainty="inferred",
        )
    elif needs or preferences:
        evidence = (needs or preferences)[0].evidence
        action = SuggestedAction(
            action="Confirm the stated need or preference and agree on a relevant next step.",
            rationale="The transcript identifies a customer need or preference, but does not state a concrete follow-up.",
            evidence=evidence,
            certainty="inferred",
        )
    else:
        action = SuggestedAction(
            action="Ask the customer to clarify their priorities and agree on a next step.",
            rationale="No clear need, preference, objection, or follow-up was detected in the transcript.",
            evidence=[],
            certainty="inferred",
        )

    return TranscriptAnalysisResponse(
        summary=" ".join(sentences[:3])[:1000],
        customer_needs=needs,
        preferences=preferences,
        objections_and_risks=objections,
        commitments=commitments,
        next_steps=next_steps,
        suggested_action=action,
    )
