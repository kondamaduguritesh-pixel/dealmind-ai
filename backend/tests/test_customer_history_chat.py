"""Tests for evidence validation in customer-history answers."""

import json
from types import SimpleNamespace

from app.services import customer_history_chat as chat


def _provider(monkeypatch, response: dict[str, object]) -> None:
    content = json.dumps(response)

    class FakeGroq:
        def __init__(self, **_: object) -> None:
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=lambda **__: SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content=content))]
            )))

    monkeypatch.setenv("GROQ_API_KEY", "synthetic-test-key")
    monkeypatch.setattr(chat, "Groq", FakeGroq)


def test_chat_keeps_only_facts_with_exact_customer_evidence(monkeypatch) -> None:
    _provider(monkeypatch, {
        "facts": [
            {"text": "The customer's stated budget is $50,000.", "source_id": "conversation:a", "evidence_quote": "Our approved budget is $50,000."},
            {"text": "A fabricated timeline.", "source_id": "conversation:a", "evidence_quote": "We will buy tomorrow."},
        ],
        "recommendations": [],
        "unknowns": [],
    })
    result = chat.answer_customer_history_question(
        question="What is the budget?", history=[],
        evidence=[{"source_id": "conversation:a", "text": "Meeting evidence: Our approved budget is $50,000."}],
    )

    assert len(result["facts"]) == 1
    assert result["facts"][0]["evidence_quote"] == "Our approved budget is $50,000."
    assert len(result["evidence"]) == 1
    assert "omitted" in result["unknowns"][-1]


def test_chat_with_no_evidence_returns_safe_unknown_without_calling_provider(monkeypatch) -> None:
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    result = chat.answer_customer_history_question(question="What is their budget?", history=[], evidence=[])
    assert result["facts"] == []
    assert result["recommendations"] == []
    assert "No CRM conversation" in result["unknowns"][0]


def test_chat_rejects_malformed_provider_output(monkeypatch) -> None:
    class FakeGroq:
        def __init__(self, **_: object) -> None:
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=lambda **__: SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content="not-json"))]
            )))

    monkeypatch.setenv("GROQ_API_KEY", "synthetic-test-key")
    monkeypatch.setattr(chat, "Groq", FakeGroq)
    try:
        chat.answer_customer_history_question(
            question="What happened?", history=[], evidence=[{"source_id": "deal:a", "text": "stage proposal"}],
        )
    except chat.CustomerHistoryChatError as exc:
        assert "invalid customer-history answer" in str(exc)
    else:
        raise AssertionError("Malformed provider output must be rejected")
