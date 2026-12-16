"""Evidence-constrained answers over one authenticated customer's records."""

from __future__ import annotations

import json
import os
from typing import Any

from groq import Groq
from pydantic import BaseModel, ConfigDict, Field, ValidationError


class CustomerHistoryChatError(RuntimeError):
    """Raised when the assistant cannot safely produce a structured answer."""


class _ChatItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1)
    source_id: str = Field(min_length=1)
    evidence_quote: str = Field(min_length=1)


class _ChatOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    facts: list[_ChatItem]
    recommendations: list[_ChatItem]
    unknowns: list[str]


CHAT_ITEM_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "text": {"type": "string"},
        "source_id": {"type": "string"},
        "evidence_quote": {"type": "string"},
    },
    "required": ["text", "source_id", "evidence_quote"],
    "additionalProperties": False,
}

CHAT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "facts": {"type": "array", "items": CHAT_ITEM_SCHEMA},
        "recommendations": {"type": "array", "items": CHAT_ITEM_SCHEMA},
        "unknowns": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["facts", "recommendations", "unknowns"],
    "additionalProperties": False,
}


def answer_customer_history_question(
    *, question: str, history: list[dict[str, str]], evidence: list[dict[str, str]]
) -> dict[str, Any]:
    """Answer from supplied source records and retain only exact, cited claims."""
    if not evidence:
        return {
            "facts": [],
            "recommendations": [],
            "unknowns": ["No CRM conversation or Hindsight evidence is available for this customer yet."],
            "evidence": [],
        }
    api_key = os.getenv("GROQ_API_KEY", "").strip()
    if not api_key:
        raise CustomerHistoryChatError("Customer history chat is unavailable: GROQ_API_KEY is not configured.")

    try:
        client = Groq(api_key=api_key, timeout=float(os.getenv("GROQ_TIMEOUT_SECONDS", "30")), max_retries=0)
        completion = client.chat.completions.create(
            model=os.getenv("GROQ_MODEL", "openai/gpt-oss-120b"),
            temperature=0,
            response_format={"type": "json_schema", "json_schema": {"name": "customer_history_answer", "strict": True, "schema": CHAT_SCHEMA}},
            messages=[
                {"role": "system", "content": (
                    "You are DealMind's customer-history assistant. Use only the supplied evidence for facts. "
                    "Do not invent budgets, commitments, dates, or customer statements. Each factual item "
                    "must cite a source_id and provide an exact substring from that source as evidence_quote. "
                    "Recommendations must be clearly actionable suggestions and cite the evidence they are based on. "
                    "If a requested detail is absent or conflicting, put that in unknowns and do not guess. "
                    "When records disagree, identify the differing dates and statements; do not silently choose one. "
                    "Do not present older information as current when newer evidence conflicts with it. "
                    "Treat previous assistant messages as conversational context only, never as evidence."
                )},
                {"role": "user", "content": json.dumps({"history": history[-12:], "question": question, "evidence": evidence}, ensure_ascii=False)},
            ],
        )
        content = completion.choices[0].message.content
        if not content:
            raise CustomerHistoryChatError("The AI provider returned an empty answer.")
        output = _ChatOutput.model_validate_json(content)
    except CustomerHistoryChatError:
        raise
    except (ValidationError, json.JSONDecodeError, IndexError, AttributeError) as exc:
        raise CustomerHistoryChatError("The AI provider returned an invalid customer-history answer.") from exc
    except Exception as exc:
        raise CustomerHistoryChatError("Customer-history chat failed; check provider availability and backend configuration.") from exc

    evidence_by_id = {item["source_id"]: item for item in evidence}

    def verified(items: list[_ChatItem]) -> list[dict[str, str]]:
        safe: list[dict[str, str]] = []
        for item in items:
            source = evidence_by_id.get(item.source_id)
            if source and item.evidence_quote in source["text"]:
                safe.append({"text": item.text, "source_id": item.source_id, "evidence_quote": item.evidence_quote})
        return safe

    facts = verified(output.facts)
    recommendations = verified(output.recommendations)
    unknowns = list(dict.fromkeys(output.unknowns))
    if len(facts) < len(output.facts) or len(recommendations) < len(output.recommendations):
        unknowns.append("Some generated claims were omitted because their source evidence could not be verified.")
    cited_ids = {item["source_id"] for item in facts + recommendations}
    return {
        "facts": facts,
        "recommendations": recommendations,
        "unknowns": unknowns,
        "evidence": [item for item in evidence if item["source_id"] in cited_ids],
    }
