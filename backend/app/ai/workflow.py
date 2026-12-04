"""Minimal runnable LangGraph workflow for one agent turn (M2a).

This is the first real, end-to-end agent slice:

    START -> prepare_turn -> detect_intent -> plan_tasks
          -> synthesize_response -> verify_response -> finalize -> END
          -> escalate_to_human -> finalize (when a human is requested or
             verification fails)

Deliberately excluded from this milestone: database writes, knowledge
retrieval, tool execution, and approvals. Those land in M2b/M3/M4/M5.
"""

from __future__ import annotations

import operator
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph

from app.ai.providers import LLMProvider
from app.ai.schemas import IntentResult, PlanResult, VerificationResult

_DEFAULT_SYSTEM_PROMPT = (
    "You are a helpful, concise customer support agent. "
    "Never invent orders, refunds, policies, or customer data. "
    "If you do not know something, say so plainly."
)

_ESCALATION_MESSAGE = (
    "I could not verify a reliable answer for this request, so I have escalated "
    "it to a human support specialist."
)


class AgentState(TypedDict, total=False):
    """State passed between graph nodes for a single turn."""

    # Input (set by the caller)
    user_message: str
    history: list[dict[str, str]]
    system_prompt: str
    llm_model: str
    temperature: float
    max_tokens: int
    confidence_threshold: float

    # Cognitive output
    intent: str
    goal: str
    needs_human: bool
    plan: list[str]

    # Response / verification
    draft_response: str
    verification: dict[str, Any]
    confidence_score: float
    final_response: str
    escalation_reason: str
    status: str

    # Reducer: append each node's trace line instead of overwriting
    trace: Annotated[list[str], operator.add]


def _system_prompt(state: AgentState) -> str:
    return state.get("system_prompt") or _DEFAULT_SYSTEM_PROMPT


def _messages(state: AgentState, instruction: str) -> list[dict[str, str]]:
    return [
        {"role": "system", "content": f"{_system_prompt(state)} {instruction}"},
        *state.get("history", []),
        {"role": "user", "content": state["user_message"]},
    ]


async def prepare_turn(state: AgentState) -> AgentState:
    """Reset per-turn transient fields before the graph runs."""
    return {
        "status": "running",
        "needs_human": False,
        "plan": [],
        "trace": ["prepare_turn"],
    }


async def detect_intent(state: AgentState, llm: LLMProvider) -> AgentState:
    """Ask the LLM for a structured intent, goal, and human-handoff flag."""
    result = await llm.generate_structured(
        _messages(state, "Analyse the customer's request. Respond with JSON only."),
        schema=IntentResult,
        model=state["llm_model"],
    )
    return {
        "intent": result.intent,
        "goal": result.goal,
        "needs_human": result.needs_human,
        "trace": [f"intent={result.intent} confidence={result.confidence:.2f}"],
    }


async def plan_tasks(state: AgentState, llm: LLMProvider) -> AgentState:
    """Ask the LLM for a short plan. Only respond/escalate are executable here."""
    if state.get("needs_human"):
        return {
            "plan": ["escalate"],
            "escalation_reason": "customer_requested",
            "trace": ["plan=escalate (customer requested a human)"],
        }

    result = await llm.generate_structured(
        _messages(
            state,
            "Plan the next step. Return JSON only. This milestone supports only "
            "'respond' and 'escalate' actions; do not plan retrieval or tools.",
        ),
        schema=PlanResult,
        model=state["llm_model"],
    )

    actions = [step.action for step in result.steps][:5] or ["respond"]
    if "escalate" in actions:
        return {
            "plan": ["escalate"],
            "escalation_reason": "planner_requested_escalation",
            "trace": ["plan=escalate"],
        }
    return {"plan": ["respond"], "trace": ["plan=respond"]}


async def synthesize_response(state: AgentState, llm: LLMProvider) -> AgentState:
    """Generate the customer-facing draft answer."""
    result = await llm.generate(
        _messages(state, "Answer the customer's request directly and briefly."),
        model=state["llm_model"],
        temperature=state.get("temperature", 0.2),
        max_tokens=state.get("max_tokens", 512),
    )
    return {
        "draft_response": result.content,
        "trace": ["synthesize_response"],
    }


async def verify_response(state: AgentState, llm: LLMProvider) -> AgentState:
    """Verify the draft for groundedness and honesty before it is sent."""
    draft = state.get("draft_response") or ""
    result = await llm.generate_structured(
        [
            {
                "role": "system",
                "content": (
                    "Verify a customer-support draft. Return JSON only with "
                    "passed, resolved, confidence, and issues. Set resolved=true "
                    "only if the customer's issue is actually resolved. Set "
                    "passed=false if the draft invents facts or is incomplete."
                ),
            },
            {
                "role": "user",
                "content": f"Customer message:\n{state['user_message']}\n\nDraft:\n{draft}",
            },
        ],
        schema=VerificationResult,
        model=state["llm_model"],
    )
    status = "completed" if result.passed else "escalated"
    trace = [
        f"verify passed={result.passed} resolved={result.resolved} "
        f"confidence={result.confidence:.2f}"
    ]
    return {
        "verification": result.model_dump(),
        "confidence_score": result.confidence,
        "status": status,
        "trace": trace,
    }


async def escalate_to_human(state: AgentState) -> AgentState:
    """Mark the turn as escalated. M2b persists the Escalation row."""
    return {
        "status": "escalated",
        "escalation_reason": state.get("escalation_reason") or "verification_failed",
        "trace": ["escalate_to_human"],
    }


async def finalize(state: AgentState) -> AgentState:
    """Pick the customer-facing message and close the turn."""
    if state.get("status") == "escalated":
        final = _ESCALATION_MESSAGE
    elif state.get("draft_response"):
        final = state["draft_response"]
    else:
        final = "I'm sorry, I could not process this request."
    return {"final_response": final, "trace": ["finalize"]}


def route_after_plan(state: AgentState) -> str:
    if state.get("needs_human") or state.get("plan") == ["escalate"]:
        return "escalate"
    return "respond"


def route_after_verify(state: AgentState) -> str:
    return "escalate" if state.get("status") == "escalated" else "finalize"


def build_workflow(llm: LLMProvider):
    """Build and compile the M2a text-only workflow.

    Dependencies are injected through closures because LangGraph calls nodes
    as ``node(state, config)`` — it does not inject arbitrary services.
    """

    async def intent_node(state: AgentState) -> AgentState:
        return await detect_intent(state, llm)

    async def plan_node(state: AgentState) -> AgentState:
        return await plan_tasks(state, llm)

    async def synthesize_node(state: AgentState) -> AgentState:
        return await synthesize_response(state, llm)

    async def verify_node(state: AgentState) -> AgentState:
        return await verify_response(state, llm)

    graph = StateGraph(AgentState)
    graph.add_node("prepare", prepare_turn)
    graph.add_node("intent", intent_node)
    graph.add_node("plan", plan_node)
    graph.add_node("synthesize", synthesize_node)
    graph.add_node("verify", verify_node)
    graph.add_node("escalate", escalate_to_human)
    graph.add_node("finalize", finalize)

    graph.add_edge(START, "prepare")
    graph.add_edge("prepare", "intent")
    graph.add_edge("intent", "plan")
    graph.add_conditional_edges(
        "plan",
        route_after_plan,
        {"respond": "synthesize", "escalate": "escalate"},
    )
    graph.add_edge("synthesize", "verify")
    graph.add_conditional_edges(
        "verify",
        route_after_verify,
        {"finalize": "finalize", "escalate": "escalate"},
    )
    graph.add_edge("escalate", "finalize")
    graph.add_edge("finalize", END)

    return graph.compile()


def initial_state(
    user_message: str,
    *,
    system_prompt: str | None = None,
    llm_model: str = "llama-3.3-70b-versatile",
    temperature: float = 0.2,
    max_tokens: int = 512,
    confidence_threshold: float = 0.65,
    history: list[dict[str, str]] | None = None,
) -> AgentState:
    """Build a fresh state for one turn."""
    return {
        "user_message": user_message,
        "history": history or [],
        "system_prompt": system_prompt or _DEFAULT_SYSTEM_PROMPT,
        "llm_model": llm_model,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "confidence_threshold": confidence_threshold,
        "trace": [],
    }
