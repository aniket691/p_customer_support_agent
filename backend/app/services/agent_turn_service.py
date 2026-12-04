"""Bridge between the LangGraph workflow and persisted conversations.

This service owns the "one agent turn" boundary:

    customer message -> workflow -> verified answer -> conversation status

It deliberately does not touch the database itself; the conversation service
persists messages and status transitions. That keeps the graph pure and
testable while still letting the API record every turn.
"""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from app.ai.providers import LLMProvider
from app.ai.workflow import build_workflow, initial_state
from app.models.conversation import ConversationStatus, SenderType


@dataclass
class AgentTurnResult:
    """Outcome of a single agent turn."""

    response: str
    workflow_status: str
    conversation_status: str
    intent: str | None = None
    goal: str | None = None
    plan: list[str] = field(default_factory=list)
    verification: dict[str, Any] = field(default_factory=dict)
    confidence: float = 0.0
    trace: list[str] = field(default_factory=list)
    latency_ms: int = 0
    resolved: bool = False
    citations: list[dict[str, Any]] = field(default_factory=list)

    def as_summary(self) -> dict[str, Any]:
        """Return the JSON-safe summary stored in message metadata."""
        return {
            "status": self.workflow_status,
            "conversation_status": self.conversation_status,
            "intent": self.intent,
            "goal": self.goal,
            "plan": self.plan,
            "verification": self.verification,
            "confidence": self.confidence,
            "latency_ms": self.latency_ms,
            "resolved": self.resolved,
            "trace": self.trace,
            "citations": self.citations,
        }


_HISTORY_ROLES = {
    SenderType.CUSTOMER.value: "user",
    SenderType.AI.value: "assistant",
    SenderType.HUMAN_AGENT.value: "assistant",
    SenderType.SYSTEM.value: "assistant",
}


def build_history(messages: list[Any], *, exclude_message_id: Any = None) -> list[dict[str, str]]:
    """Convert persisted messages into provider-neutral chat history.

    Only role/content pairs are forwarded, so internal metadata never leaks
    into the prompt. The triggering customer message is excluded because the
    workflow appends it explicitly.
    """
    history: list[dict[str, str]] = []
    for message in messages:
        if exclude_message_id is not None and message.id == exclude_message_id:
            continue
        role = _HISTORY_ROLES.get(message.sender_type)
        if role is None or not message.content.strip():
            continue
        history.append({"role": role, "content": message.content})
    return history[-20:]


def _conversation_status(result: dict[str, Any]) -> tuple[str, bool]:
    """Map workflow output to a conversation status without over-claiming."""
    if result.get("status") == "escalated":
        return ConversationStatus.ESCALATED.value, False

    verification = result.get("verification") or {}
    resolved = bool(verification.get("passed") and verification.get("resolved"))
    if resolved:
        return ConversationStatus.RESOLVED.value, True
    return ConversationStatus.AI_HANDLING.value, False


class AgentTurnService:
    """Run the real agent workflow for one customer message."""

    def __init__(
        self,
        llm: LLMProvider,
        *,
        llm_model: str = "llama-3.3-70b-versatile",
        temperature: float = 0.2,
        max_tokens: int = 512,
        system_prompt: str | None = None,
        confidence_threshold: float = 0.65,
        retriever: Callable[[str], Awaitable[list[dict[str, Any]]]] | None = None,
    ) -> None:
        self.llm = llm
        self.llm_model = llm_model
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.system_prompt = system_prompt
        self.confidence_threshold = confidence_threshold
        self.retriever = retriever

    async def run(
        self,
        user_message: str,
        *,
        history: list[dict[str, str]] | None = None,
    ) -> AgentTurnResult:
        """Execute one turn and return a persisted-ready result."""
        started = time.perf_counter()
        workflow = build_workflow(self.llm, retriever=self.retriever)
        state = initial_state(
            user_message,
            system_prompt=self.system_prompt,
            llm_model=self.llm_model,
            temperature=self.temperature,
            max_tokens=self.max_tokens,
            confidence_threshold=self.confidence_threshold,
            history=history or [],
        )
        result = await workflow.ainvoke(state, config={"recursion_limit": 25})
        latency_ms = int((time.perf_counter() - started) * 1000)

        conversation_status, resolved = _conversation_status(result)
        verification = result.get("verification") or {}
        return AgentTurnResult(
            response=result.get("final_response") or "I could not process this request.",
            workflow_status=result.get("status") or "completed",
            conversation_status=conversation_status,
            intent=result.get("intent"),
            goal=result.get("goal"),
            plan=list(result.get("plan") or []),
            verification=verification,
            confidence=float(result.get("confidence_score") or 0.0),
            trace=list(result.get("trace") or []),
            latency_ms=latency_ms,
            resolved=resolved,
            citations=list(result.get("citations") or []),
        )
