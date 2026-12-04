"""Tests for the M2a text-only LangGraph workflow."""

from __future__ import annotations

import pytest

from app.ai.providers import LLMResponse
from app.ai.schemas import IntentResult, PlanResult, PlanStep, VerificationResult
from app.ai.workflow import build_workflow, initial_state


class StubLLM:
    """Scripted provider implementing the LLMProvider protocol for tests."""

    def __init__(
        self,
        *,
        needs_human: bool = False,
        passed: bool = True,
        resolved: bool = True,
    ) -> None:
        self.needs_human = needs_human
        self.passed = passed
        self.resolved = resolved

    async def generate(
        self,
        messages: list[dict[str, str]],
        *,
        model: str | None = None,
        temperature: float = 0.2,
        max_tokens: int = 1024,
    ) -> LLMResponse:
        return LLMResponse(
            content="Your order is on the way.",
            model=model or "stub",
        )

    async def generate_structured(
        self,
        messages: list[dict[str, str]],
        schema: type,
        *,
        model: str | None = None,
        temperature: float = 0.0,
    ):
        if schema is IntentResult:
            return IntentResult(
                intent="order_status",
                goal="Find out where the order is",
                needs_human=self.needs_human,
                confidence=0.9,
            )
        if schema is PlanResult:
            return PlanResult(
                steps=[PlanStep(action="respond", description="Answer the customer")],
                needs_retrieval=False,
            )
        if schema is VerificationResult:
            return VerificationResult(
                passed=self.passed,
                resolved=self.resolved,
                confidence=0.9,
                issues=[],
            )
        raise TypeError(f"Unsupported schema: {schema!r}")


async def _run(llm: StubLLM) -> dict:
    workflow = build_workflow(llm)
    return await workflow.ainvoke(
        initial_state("Where is my order?"),
        config={"recursion_limit": 20},
    )


@pytest.mark.asyncio
async def test_workflow_completes_with_verified_response() -> None:
    result = await _run(StubLLM())

    assert result["status"] == "completed"
    assert result["intent"] == "order_status"
    assert result["plan"] == ["respond"]
    assert "couldn’t find enough information" in result["final_response"]
    assert result["verification"]["passed"] is True
    assert result["verification"]["resolved"] is False
    assert "finalize" in result["trace"]


@pytest.mark.asyncio
async def test_workflow_escalates_when_human_requested() -> None:
    result = await _run(StubLLM(needs_human=True))

    assert result["status"] == "escalated"
    assert result["escalation_reason"] == "customer_requested"
    assert "human support specialist" in result["final_response"].lower()


@pytest.mark.asyncio
async def test_workflow_escalates_when_verification_fails() -> None:
    result = await _run(StubLLM(passed=False))

    assert result["status"] == "escalated"
    assert result["escalation_reason"] == "verification_failed"
    assert result["verification"]["passed"] is False
