"""Groq-backed, evidence-grounded sales transcript analysis."""

from __future__ import annotations

import json
import logging
import os
from typing import TYPE_CHECKING

from groq import Groq
from pydantic import ValidationError

if TYPE_CHECKING:
    from app.api.conversation_intelligence import TranscriptAnalysisResponse


logger = logging.getLogger(__name__)

ANALYSIS_JSON_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        **{
            field: {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "text": {"type": "string"},
                        "evidence": {"type": "array", "items": {"type": "string"}},
                        "certainty": {"type": "string", "enum": ["explicit", "inferred"]},
                    },
                    "required": ["text", "evidence", "certainty"],
                    "additionalProperties": False,
                },
            }
            for field in (
                "customer_needs",
                "preferences",
                "objections_and_risks",
                "commitments",
                "next_steps",
                "budgets_and_pricing",
                "competitors",
                "buying_signals",
                "stakeholders",
                "technical_requirements",
                "security_requirements",
                "timelines",
                "purchase_intent",
                "risks_and_blockers",
                "unanswered_questions",
            )
        },
        "suggested_action": {
            "type": "object",
            "properties": {
                "action": {"type": "string"},
                "rationale": {"type": "string"},
                "evidence": {"type": "array", "items": {"type": "string"}},
                "certainty": {"type": "string", "enum": ["explicit", "inferred"]},
            },
            "required": ["action", "rationale", "evidence", "certainty"],
            "additionalProperties": False,
        },
    },
    "required": [
        "summary",
        "customer_needs",
        "preferences",
        "objections_and_risks",
        "commitments",
        "next_steps",
        "budgets_and_pricing",
        "competitors",
        "buying_signals",
        "stakeholders",
        "technical_requirements",
        "security_requirements",
        "timelines",
        "purchase_intent",
        "risks_and_blockers",
        "unanswered_questions",
        "suggested_action",
    ],
    "additionalProperties": False,
}


class GroqTranscriptAnalysisError(RuntimeError):
    """Raised when Groq analysis cannot be completed safely."""


def analyze_transcript_with_groq(transcript: str) -> TranscriptAnalysisResponse:
    """Analyze a transcript and reject any finding whose quote is not verbatim.

    ``GROQ_API_KEY`` is read only from the backend process environment. The key
    must never be passed to or exposed by a client.
    """
    api_key = os.getenv("GROQ_API_KEY", "").strip()
    if not api_key:
        raise GroqTranscriptAnalysisError(
            "Groq transcript analysis is unavailable: GROQ_API_KEY is not configured."
        )
    if not transcript or not transcript.strip():
        raise ValueError("Transcript must not be empty.")

    # Import lazily because the route calls this service and owns the response schema.
    from app.api.conversation_intelligence import TranscriptAnalysisResponse

    try:
        client = Groq(
            api_key=api_key,
            timeout=float(os.getenv("GROQ_TIMEOUT_SECONDS", "30")),
            max_retries=0,
        )
        completion = client.chat.completions.create(
            model=os.getenv("GROQ_MODEL", "openai/gpt-oss-120b"),
            temperature=0,
            response_format={
                "type": "json_schema",
                "json_schema": {
                    "name": "transcript_analysis",
                    "strict": True,
                    "schema": ANALYSIS_JSON_SCHEMA,
                },
            },
            messages=[
                {
                    "role": "system",
                    "content": (
                        "Analyze sales transcripts. Return only JSON matching the requested "
                        "TranscriptAnalysisResponse fields: summary, customer_needs, "
                        "preferences, objections_and_risks, commitments, next_steps, "
                        "budgets_and_pricing, competitors, buying_signals, stakeholders, "
                        "technical_requirements, security_requirements, timelines, "
                        "purchase_intent, risks_and_blockers, unanswered_questions, "
                        "suggested_action. Each finding has text, evidence (an array of "
                        "exact verbatim quote(s) copied from the transcript), and certainty "
                        "('explicit' or 'inferred'). Every finding about a need, preference, "
                        "objection/risk, commitment, or next step MUST include at least one "
                        "exact supporting quote. Never invent facts or quotes. If there is "
                        "no evidence for a category, return an empty array. Never treat a quoted "
                        "price as an approved budget unless the transcript explicitly says it is "
                        "approved. Treat hypothetical language as hypothetical, not a commitment. "
                        "Preserve conflicting or outdated statements as separate findings with "
                        "their dates/context when available. Mark uncertainty instead of resolving "
                        "conflicts by guessing. Suggested action "
                        "must be conservative; its evidence must also be exact transcript "
                        "quotes, or an empty array if it is general discovery advice."
                    ),
                },
                {"role": "user", "content": f"Transcript:\n{transcript}"},
            ],
        )
        content = completion.choices[0].message.content
        if not content:
            raise GroqTranscriptAnalysisError("Groq returned an empty analysis.")
        result = TranscriptAnalysisResponse.model_validate(json.loads(content))
    except GroqTranscriptAnalysisError:
        raise
    except (ValidationError, json.JSONDecodeError, IndexError, AttributeError) as exc:
        raise GroqTranscriptAnalysisError(
            "Groq returned an invalid transcript analysis response."
        ) from exc
    except Exception as exc:
        logger.exception("Groq transcript analysis provider call failed")
        raise GroqTranscriptAnalysisError(
            "Groq transcript analysis failed; check provider availability and backend configuration."
        ) from exc

    findings = (
        result.customer_needs
        + result.preferences
        + result.objections_and_risks
        + result.commitments
        + result.next_steps
        + result.budgets_and_pricing
        + result.competitors
        + result.buying_signals
        + result.stakeholders
        + result.technical_requirements
        + result.security_requirements
        + result.timelines
        + result.purchase_intent
        + result.risks_and_blockers
        + result.unanswered_questions
    )
    for finding in findings:
        if not finding.evidence or any(quote not in transcript for quote in finding.evidence):
            raise GroqTranscriptAnalysisError(
                "Groq returned a finding without exact supporting transcript evidence."
            )
    if any(quote not in transcript for quote in result.suggested_action.evidence):
        raise GroqTranscriptAnalysisError(
            "Groq returned suggested-action evidence that is not an exact transcript quote."
        )
    return result
