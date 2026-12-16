"""Unit checks for non-blocking provider calls in async CRM handlers."""

import asyncio
from threading import Event

import pytest

from app.api import crm


def test_groq_analysis_runs_outside_the_event_loop(monkeypatch: pytest.MonkeyPatch) -> None:
    worker_started = Event()
    loop_progressed = Event()

    def slow_provider_call(transcript: str) -> str:
        assert transcript == "synthetic transcript"
        worker_started.set()
        assert loop_progressed.wait(timeout=1.0)
        return "analysis"

    monkeypatch.setattr(crm, "analyze_transcript_with_groq", slow_provider_call)

    async def event_loop_work() -> None:
        for _ in range(100):
            if worker_started.is_set():
                loop_progressed.set()
                return
            await asyncio.sleep(0.005)
        pytest.fail("Groq worker did not start")

    async def run() -> str:
        result, _ = await asyncio.gather(
            crm._analyze_transcript_without_blocking("synthetic transcript"),
            event_loop_work(),
        )
        return result

    assert asyncio.run(run()) == "analysis"


def test_groq_provider_failure_propagates_to_route_handler(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services.groq_transcript_analysis import GroqTranscriptAnalysisError

    def failed_provider_call(_: str) -> None:
        raise GroqTranscriptAnalysisError("synthetic provider failure")

    monkeypatch.setattr(crm, "analyze_transcript_with_groq", failed_provider_call)

    async def run() -> None:
        await crm._analyze_transcript_without_blocking("synthetic transcript")

    with pytest.raises(GroqTranscriptAnalysisError, match="synthetic provider failure"):
        asyncio.run(run())
