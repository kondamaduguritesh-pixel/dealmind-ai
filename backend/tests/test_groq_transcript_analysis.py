"""Synthetic tests for Groq transcript validation and evidence requirements."""

import json
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.api.conversation_intelligence import TranscriptAnalysisRequest
from app.services import groq_transcript_analysis as service


FIELDS = (
    "customer_needs", "preferences", "objections_and_risks", "commitments", "next_steps",
    "budgets_and_pricing", "competitors", "buying_signals", "stakeholders",
    "technical_requirements", "security_requirements", "timelines", "purchase_intent",
    "risks_and_blockers", "unanswered_questions",
)


def _payload() -> dict[str, object]:
    result: dict[str, object] = {"summary": "The transcript records a quote and a lower approved budget."}
    result.update({field: [] for field in FIELDS})
    result["suggested_action"] = {"action": "Confirm scope.", "rationale": "The buyer cited a budget gap.", "evidence": [], "certainty": "inferred"}
    return result


def _fake_provider(monkeypatch: pytest.MonkeyPatch, content: str) -> None:
    class FakeGroq:
        def __init__(self, **_: object) -> None:
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=lambda **__: SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content=content))]
            )))

    monkeypatch.setenv("GROQ_API_KEY", "synthetic-test-key")
    monkeypatch.setattr(service, "Groq", FakeGroq)


def test_analysis_preserves_quote_and_approved_budget_as_separate_facts(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = _payload()
    payload["budgets_and_pricing"] = [
        {"text": "The quoted package price is INR 75,000.", "evidence": ["The quoted package costs INR 75,000."], "certainty": "explicit"},
        {"text": "The approved budget is INR 50,000.", "evidence": ["Our approved budget is INR 50,000."], "certainty": "explicit"},
    ]
    _fake_provider(monkeypatch, json.dumps(payload))
    analysis = service.analyze_transcript_with_groq(
        "The quoted package costs INR 75,000. Our approved budget is INR 50,000."
    )
    assert len(analysis.budgets_and_pricing) == 2
    assert "approved budget" in analysis.budgets_and_pricing[1].text


def test_analysis_discards_quote_not_found_in_transcript(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = _payload()
    payload["customer_needs"] = [{"text": "Needs security review.", "evidence": ["We require SOC 2."], "certainty": "explicit"}]
    _fake_provider(monkeypatch, json.dumps(payload))

    analysis = service.analyze_transcript_with_groq("We need a product overview.")

    assert analysis.customer_needs == []


def test_provider_timeout_is_reported_safely(monkeypatch: pytest.MonkeyPatch) -> None:
    class TimeoutGroq:
        def __init__(self, **_: object) -> None:
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=lambda **__: (_ for _ in ()).throw(TimeoutError())))

    monkeypatch.setenv("GROQ_API_KEY", "synthetic-test-key")
    monkeypatch.setattr(service, "Groq", TimeoutGroq)
    with pytest.raises(service.GroqTranscriptAnalysisError, match="Groq transcript analysis failed"):
        service.analyze_transcript_with_groq("A sufficiently long test transcript.")


def test_malformed_and_missing_provider_fields_are_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_provider(monkeypatch, "not-json")
    with pytest.raises(service.GroqTranscriptAnalysisError, match="invalid transcript analysis response"):
        service.analyze_transcript_with_groq("A sufficiently long test transcript.")

    _fake_provider(monkeypatch, json.dumps({"summary": "incomplete"}))
    with pytest.raises(service.GroqTranscriptAnalysisError, match="invalid transcript analysis response"):
        service.analyze_transcript_with_groq("A sufficiently long test transcript.")


def test_empty_and_oversized_transcripts_are_rejected() -> None:
    with pytest.raises(ValueError, match="must not be empty"):
        service.analyze_transcript_with_groq("  ")
    with pytest.raises(ValidationError):
        TranscriptAnalysisRequest(transcript="x" * 30001)


def test_analysis_accepts_whitespace_only_quote_formatting_and_returns_source_span(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    transcript = "Sarah said:\nOur budget is approximately $40,000 per year.\n"
    payload = _payload()
    payload["budgets_and_pricing"] = [
        {
            "text": "The annual budget is approximately $40,000.",
            "evidence": ["Our budget is approximately  $40,000 per year."],
            "certainty": "explicit",
        }
    ]
    _fake_provider(monkeypatch, json.dumps(payload))

    analysis = service.analyze_transcript_with_groq(transcript)

    assert analysis.budgets_and_pricing[0].evidence == [
        "Our budget is approximately $40,000 per year."
    ]


def test_analysis_discards_unsupported_findings_without_losing_supported_findings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    transcript = "We currently manage everything using spreadsheets."
    payload = _payload()
    payload["customer_needs"] = [
        {
            "text": "The buyer requires SOC 2 certification.",
            "evidence": ["We require SOC 2 certification."],
            "certainty": "explicit",
        },
        {
            "text": "The team currently uses spreadsheets.",
            "evidence": ["We currently manage everything using spreadsheets."],
            "certainty": "explicit",
        },
    ]
    _fake_provider(monkeypatch, json.dumps(payload))

    analysis = service.analyze_transcript_with_groq(transcript)

    assert len(analysis.customer_needs) == 1
    assert analysis.customer_needs[0].evidence == [transcript]


def test_analysis_uses_neutral_action_when_action_evidence_is_unverifiable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload = _payload()
    payload["suggested_action"] = {
        "action": "Escalate the security review immediately.",
        "rationale": "The customer demanded SOC 2 certification.",
        "evidence": ["The customer demanded SOC 2 certification."],
        "certainty": "explicit",
    }
    _fake_provider(monkeypatch, json.dumps(payload))

    analysis = service.analyze_transcript_with_groq("The customer requested a product overview.")

    assert analysis.suggested_action.evidence == []
    assert analysis.suggested_action.action == (
        "Confirm the customer's priorities and any remaining questions."
    )
