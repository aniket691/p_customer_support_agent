"""Structured LLM output schemas used by the agent workflow.

Keeping these as Pydantic models (instead of parsing prose) is what makes
intent, planning, and verification deterministic and testable.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

PlanAction = Literal["respond", "escalate", "retrieve", "call_tool"]


class IntentResult(BaseModel):
    """Result of the intent-detection node."""

    intent: str = Field(description="Short machine-readable intent label")
    goal: str = Field(description="What the customer wants to achieve")
    needs_human: bool = Field(
        default=False,
        description=(
            "True when the customer explicitly asks for a human or the issue is unsafe to automate"
        ),
    )
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)


class PlanStep(BaseModel):
    """One step in the agent's plan."""

    action: PlanAction
    description: str


class PlanResult(BaseModel):
    """Result of the planning node."""

    steps: list[PlanStep] = Field(default_factory=list)
    needs_retrieval: bool = Field(default=False)


class VerificationResult(BaseModel):
    """Result of the response-verification node."""

    passed: bool
    resolved: bool = Field(
        default=False,
        description="True only when the issue is actually resolved, not merely answered",
    )
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    issues: list[str] = Field(default_factory=list)


__all__ = [
    "IntentResult",
    "PlanAction",
    "PlanResult",
    "PlanStep",
    "VerificationResult",
]
