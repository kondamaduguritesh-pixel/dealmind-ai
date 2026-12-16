"""Groq-backed, evidence-grounded sales transcript analysis."""

from __future__ import annotations

import json
import logging
import os
import re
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
    """Analyze a transcript and keep only findings with verifiable verbatim evidence.

    Whitespace-only formatting differences in provider quotations are reconciled
    against the source transcript. Unsupported findings are omitted individually
    rather than causing otherwise valid analysis to fail.

    ``GROQ_API_KEY`` is read only from the backend process environment. The key
    must never be passed to or exposed by a client.
    """
    if not transcript or not transcript.strip():
        raise ValueError("Transcript must not be empty.")
    api_key = os.getenv("GROQ_API_KEY", "").strip()
    if not api_key:
        raise GroqTranscriptAnalysisError(
            "Groq transcript analysis is unavailable: GROQ_API_KEY is not configured."
        )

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

    def recover_verbatim_quote(quote: str) -> str | None:
        """Return the exact source span, allowing whitespace-only formatting differences."""
        parts = quote.strip().split()
        if not parts:
            return None
        # Whitespace is the only normalization permitted: words, case, and punctuation
        # must still match the transcript exactly.
        pattern = re.compile(r"\s+".join(re.escape(part) for part in parts))
        match = pattern.search(transcript)
        return match.group(0) if match else None

    finding_fields = (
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
    updates: dict[str, object] = {}
    discarded_findings = 0
    for field in finding_fields:
        verified_findings = []
        for finding in getattr(result, field):
            verified_quotes = [
                source_quote
                for quote in finding.evidence
                if (source_quote := recover_verbatim_quote(quote)) is not None
            ]
            if not verified_quotes:
                discarded_findings += 1
                continue
            verified_findings.append(
                finding.model_copy(update={"evidence": verified_quotes})
            )
        updates[field] = verified_findings

    action_quotes = [
        source_quote
        for quote in result.suggested_action.evidence
        if (source_quote := recover_verbatim_quote(quote)) is not None
    ]
    suggested_action = result.suggested_action
    if result.suggested_action.evidence and not action_quotes:
        # Do not return a potentially unsupported provider-generated action. Keep a
        # neutral discovery action that makes no claim about the customer.
        suggested_action = suggested_action.model_copy(
            update={
                "action": "Confirm the customer's priorities and any remaining questions.",
                "rationale": "The generated action did not include verifiable transcript evidence.",
                "evidence": [],
                "certainty": "inferred",
            }
        )
    else:
        suggested_action = suggested_action.model_copy(update={"evidence": action_quotes})
    updates["suggested_action"] = suggested_action

    if discarded_findings:
        logger.warning(
            "Discarded %s Groq finding(s) because they lacked verifiable transcript evidence.",
            discarded_findings,
        )
    return result.model_copy(update=updates)
