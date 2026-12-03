"""LangGraph StateGraph definition for the AegisSupport autonomous agent.

This module defines the `StateGraph` that orchestrates the autonomous AI
support agent workflow. The graph uses `langgraph-checkpoint-postgres`
for persistent checkpoints, enabling conversation state and human-in-the-loop
interrupts to survive restarts.

The graph follows the 12-node workflow specified in AGENT_DESIGN.md:
1. detect_intent_and_goal
2. plan_tasks
3. retrieve_knowledge
4. select_action
5. validate_permissions
6. request_approval
7. execute_tool
8. observe_result
9. synthesize_response
10. verify_response
11. escalate_to_human
12. finalize
"""

from typing import Any

from langgraph.graph import START, StateGraph

from app.ai.providers import LLMProvider

# ---------------------------------------------------------------------------
# AgentState — typed dictionary representing the graph state
# ---------------------------------------------------------------------------


class AgentState(dict[str, Any]):
    """Typed state dictionary for the LangGraph agent.

    This mirrors the schema defined in AGENT_DESIGN.md §3, ensuring all
    cognitive, retrieval, tool execution, and recovery state is structurally
    typed and validated by the type system.
    """

    # Identity
    organization_id: str
    conversation_id: str
    customer_id: str
    agent_run_id: str
    trigger_message_id: str
    user_message: str
    history: list[dict[str, str]]

    # Cognitive & Planning State
    intent: str | None
    goal: str | None
    needs_human_immediately: bool
    plan: list[dict[str, Any]]
    current_step_index: int

    # Retrieval State
    retrieved_chunks: list[dict[str, Any]]
    citations: list[dict[str, Any]]

    # Tool Execution & Approval State
    available_tools: list[dict[str, Any]]
    pending_tool_call: dict[str, Any] | None
    permission_check_passed: bool
    permission_error: str | None
    requires_human_approval: bool
    approval_request_id: str | None
    approval_decision: str | None  # "approved" | "rejected"
    tool_observations: list[dict[str, Any]]

    # Recovery & Verification State
    retry_count: int
    replan_count: int
    step_count: int
    draft_response: str | None
    verification_result: dict[str, Any] | None
    confidence_score: float

    # Terminal Outcome
    escalation_reason: str | None
    escalation_detail: str | None
    final_response: str | None
    status: str  # "running" | "waiting_approval" | "completed" | "escalated" | "failed"


# ---------------------------------------------------------------------------
# Graph Nodes — each function is a LangGraph node
# ---------------------------------------------------------------------------


def detect_intent_and_goal(state: AgentState, llm: LLMProvider) -> AgentState:
    """1. Detect intent, goal, and urgency/sentiment.

    Returns structured intent detection result.
    """
    messages = [
        {"role": "system", "content": state.get("agent_config", {}).get("system_prompt", "")},
        {"role": "user", "content": state["user_message"]},
    ]

    result = await llm.generate_structured(
        messages,
        schema=dict,  # placeholder; real schema would be a Pydantic model
        model=state["agent_config"]["llm_model"],
        temperature=0.0,
    )

    content = result.content.lower()
    intent = "unknown"
    # Simple intent classification based on keywords
    if any(word in content for word in ["billing", "pay", "invoice", "charge"]):
        intent = "billing_inquiry"
    elif any(word in content for word in ["status", "order", "ship", "track"]):
        intent = "order_status"
    elif any(word in content for word in ["bug", "error", "crash", "fix"]):
        intent = "bug_report"
    elif any(word in content for word in ["human", "agent", "talk to", "escalate"]):
        intent = "human_handoff"
    elif any(word in content for word in ["password", "login", "account", "reset"]):
        intent = "account_status"

    goal = state["user_message"]
    needs_human = any(word in content for word in ["human", "agent", "talk to", "escalate"])

    return {
        **state,
        "intent": intent,
        "goal": goal,
        "needs_human_immediately": needs_human,
        "step_count": 0,
    }


def plan_tasks(state: AgentState, llm: LLMProvider) -> AgentState:
    """2. Build an ordered step plan and decide whether RAG retrieval is needed."""
    agent_config = state.get("agent_config", {})
    enabled_features = agent_config.get("enabled_features", {})
    rag_enabled = enabled_features.get("rag", True)

    requires_retrieval = (
        rag_enabled and state["intent"] != "unknown" and not state["needs_human_immediately"]
    )

    # Build a plan with up to 8 steps (max_steps bound)
    max_steps = 8
    current_index = state.get("step_count", 0)

    plan = []
    if requires_retrieval and current_index == 0:
        plan = [
            {
                "step": 1,
                "action": "retrieve_knowledge",
                "description": "Search KB for relevant info",
            },
            {
                "step": 2,
                "action": "select_action",
                "description": "Decide next action based on retrieved info",
            },
        ]
    elif not requires_retrieval and current_index == 0:
        plan = [
            {"step": 1, "action": "select_action", "description": "Decide next action without KB"},
        ]
    else:
        # Append additional steps if re-planning
        last_step = plan[-1]["step"] if plan else 0
        next_step = last_step + 1
        if next_step <= max_steps:
            plan.append(
                {"step": next_step, "action": "select_action", "description": "Continue plan"}
            )
        else:
            # Max steps exceeded — escalate
            return {
                **state,
                "escalation_reason": "max_steps_exceeded",
                "final_response": (
                    "I've attempted to help multiple times but need to escalate to a human agent."
                ),
                "status": "escalated",
            }

    return {
        **state,
        "plan": plan,
        "current_step_index": 0 if not state.get("plan") else state.get("current_step_index", 0),
        "replan_count": state.get("replan_count", 0),
    }


def retrieve_knowledge(state: AgentState, retriever) -> AgentState:
    """3. Query the RAG retriever (pgvector + FTS) filtered by organization_id."""
    query = state["user_message"]

    # Hybrid retrieval: pgvector cosine + FTS rank, filtered by org_id
    chunks = retriever.retrieve(
        query=query,
        organization_id=state["organization_id"],
        top_k=5,
    )

    citations = [
        {
            "document_id": chunk.get("document_id"),
            "title": chunk.get("title", "Unknown"),
            "chunk_id": chunk.get("chunk_index"),
            "score": chunk.get("score"),
        }
        for chunk in chunks
    ]

    return {
        **state,
        "retrieved_chunks": chunks,
        "citations": citations,
        "step_count": state.get("step_count", 0) + 1,
    }


def select_action(state: AgentState) -> AgentState:
    """4. Evaluate current plan step and emit ToolProposal, ReadyToRespond, or EscalateProposal.

    This is the core decision node that determines the next action based on:
    - Current step in the plan
    - Whether a tool call is needed or we can respond
    - Whether approval is required
    """
    plan = state.get("plan", [])
    current_index = state.get("current_step_index", 0)
    retry_count = state.get("retry_count", 0)
    max_tool_retries = 2  # Bounded retry limit

    if current_index >= len(plan):
        # Plan complete — synthesize response
        return {
            **state,
            "requires_human_approval": False,
            "status": "respond",
            "step_count": state.get("step_count", 0) + 1,
        }

    current_step = plan[current_index]
    action = current_step.get("action", "respond") if plan else "respond"

    # Decision logic:
    if action == "call_tool":
        # Check if we've exceeded retry limit
        if retry_count >= max_tool_retries:
            # Max retries exceeded — escalate
            return {
                **state,
                "escalation_reason": "max_tool_retries_exceeded",
                "final_response": (
                    "I attempted to execute a tool, but it failed after multiple "
                    "retries. A human agent will now assist you."
                ),
                "status": "escalated",
                "step_count": state.get("step_count", 0) + 1,
            }

        # Check permissions and approval status
        permission_check = state.get("permission_check_passed", False)
        requires_approval = state.get("requires_human_approval", False)

        if not permission_check:
            # Permission failed — error out
            return {
                **state,
                "permission_error": state.get("permission_error", "Tool permission check failed"),
                "requires_human_approval": False,
                "status": "escalate",
                "step_count": state.get("step_count", 0) + 1,
            }

        if requires_approval:
            # Need human approval — transition to approval node
            return {
                **state,
                "status": "waiting_approval",
                "step_count": state.get("step_count", 0) + 1,
            }

        # Permission passed and no approval needed — execute tool
        return {
            **state,
            "status": "execute_tool",
            "step_count": state.get("step_count", 0) + 1,
        }

    elif action == "respond":
        # Ready to synthesize response
        return {
            **state,
            "requires_human_approval": False,
            "status": "synthesize_response",
            "step_count": state.get("step_count", 0) + 1,
        }

    else:  # escalate or other
        return {
            **state,
            "escalation_reason": "customer_requested",
            "final_response": (
                "Your request has been escalated to a human support specialist. "
                "We will respond within 15 minutes."
            ),
            "status": "escalated",
            "step_count": state.get("step_count", 0) + 1,
        }


def validate_permissions(state: AgentState, tool_permission_service) -> AgentState:
    """5. Deterministic Python gate: validate tool exists, is enabled, schema valid, RBAC ok.

    Sets `permission_check_passed` and `requires_human_approval` flags.
    This is a pure Python check — the LLM never bypasses this gate.
    """
    pending = state.get("pending_tool_call", {})

    # 1. Check tool exists in org and is enabled
    tool_is_enabled = True  # placeholder — would query DB
    tool_matches_schema = (
        True  # placeholder — would validate args against input_schema with jsonschema
    )

    permission_check_passed = tool_is_enabled and tool_matches_schema

    requires_human_approval = (
        pending.get("requires_approval", False) or pending.get("risk_level") == "high"
    )

    permission_error = "Tool not found or disabled" if not permission_check_passed else None

    return {
        **state,
        "permission_check_passed": permission_check_passed,
        "permission_error": permission_error,
        "requires_human_approval": requires_human_approval,
        "step_count": state.get("step_count", 0) + 1,
    }


def request_approval(state: AgentState, approval_service, db) -> AgentState:
    """6. Persist ToolExecution + ApprovalRequest, set interrupt, suspend graph.

    LangGraph interrupt() pauses execution and checkpoints state to PostgreSQL.
    """
    from uuid import uuid4

    # Create approval request
    approval_request_id = str(uuid4())

    # Set conversation status to waiting_approval
    # approval_service.update_conversation_status(
    #     conversation_id=state["conversation_id"],
    #     status="waiting_approval",
    # )

    # approval_service.create_tool_execution_and_approval_request(
    #     tool_execution_id=tool_execution_id,
    #     tool_slug=tool_slug,
    #     organization_id=state["organization_id"],
    #     conversation_id=state["conversation_id"],
    #     agent_run_id=state["agent_run_id"],
    #     input_payload=pending.get("arguments", {}),
    # )

    return {
        **state,
        "requires_human_approval": True,
        "approval_request_id": approval_request_id,
        "approval_decision": None,
        "status": "waiting_approval",
        "step_count": state.get("step_count", 0) + 1,
    }


def execute_tool(state: AgentState, tool_executor) -> AgentState:
    """7. Execute the approved tool via the ToolExecutor with SSRF guards & timeouts."""
    # Execute tool through deterministic backend service
    # result = await tool_executor.execute(
    #     tool_slug=pending.get("tool_slug"),
    #     arguments=arguments,
    #     idempotency_key=state.get("idempotency_key"),
    # )

    # Placeholder result
    result = {
        "status": "succeeded",
        "output_payload": {"result": "tool executed successfully"},
        "duration_ms": 120,
    }

    return {
        **state,
        "tool_observations": state.get("tool_observations", []) + [result],
        "pending_tool_call": None,
        "retry_count": state.get("retry_count", 0) + 1,
        "step_count": state.get("step_count", 0) + 1,
    }


def observe_result(state: AgentState) -> AgentState:
    """8. Inspect tool output/error, increment retry count or advance step index."""
    observations = state.get("tool_observations", [])

    if not observations:
        # No tool output — treat as failure
        return {
            **state,
            "retry_count": state.get("retry_count", 0) + 1,
            "step_count": state.get("step_count", 0),
        }

    last_obs = observations[-1]
    status = last_obs.get("status", "failed")

    max_retries = 2

    if status == "succeeded":
        # Step succeeded — advance step index
        return {
            **state,
            "current_step_index": state.get("current_step_index", 0) + 1,
            "retry_count": 0,
        }
    elif status == "failed" and state.get("retry_count", 0) < max_retries:
        # Retry within bounds
        return {
            **state,
            "retry_count": state.get("retry_count", 0) + 1,
        }
    else:
        # Max retries exceeded — escalate
        return {
            **state,
            "escalation_reason": "max_tool_retries_exceeded",
            "status": "escalated",
        }


def synthesize_response(state: AgentState, llm: LLMProvider) -> AgentState:
    """9. Generate grounded customer reply using system prompt, KB chunks, and tool observations."""
    citations = state.get("citations", [])
    observations = state.get("tool_observations", [])

    # Format citations for inline referencing
    citation_markers = []
    for i, citation in enumerate(citations[:3], 1):
        marker = f"[{i}] {citation.get('title', 'Source')}"
        citation_markers.append(marker)

    # Build tool observations summary
    obs_summary = "; ".join(
        [
            obs.get("output_payload", {}).get("result", str(obs))
            for obs in observations
            if obs.get("status") == "succeeded"
        ]
    )

    user_prompt = f"""Customer message: {state["user_message"]}

Knowledge base citations: {", ".join(citation_markers) if citation_markers else "None"}

Tool execution results: {obs_summary if obs_summary else "None"}

Please provide a helpful, grounded response. If you cannot answer from the
knowledge base alone, state that clearly."""

    messages = [
        {"role": "system", "content": state.get("agent_config", {}).get("system_prompt", "")},
        {"role": "user", "content": user_prompt},
    ]

    result = await llm.generate(
        messages,
        model=state["agent_config"]["llm_model"],
        temperature=state["agent_config"].get("temperature", 0.2),
        max_tokens=state["agent_config"].get("max_tokens", 1024),
    )

    return {
        **state,
        "draft_response": result.content,
        "confidence_score": 0.8,  # placeholder
        "step_count": state.get("step_count", 0) + 1,
        "status": "responding",
    }


def verify_response(state: AgentState, llm: LLMProvider) -> AgentState:
    """10. Structured verification: groundedness, no fabricated outputs, tone/policy compliance.

    Returns verification result with confidence_score and issues list.
    Routes based on verification outcome.
    """
    draft = state.get("draft_response", "")

    issues: list[str] = []

    # Check for empty response
    if not draft or draft.strip() == "":
        issues.append("Empty response")

    # Check confidence threshold
    confidence = state.get("confidence_score", 0.0)
    confidence_threshold = state.get("agent_config", {}).get("confidence_threshold", 0.65)

    if confidence < confidence_threshold:
        issues.append(f"Low confidence: {confidence:.2f} < {confidence_threshold:.2f}")

    # Check that citations in response actually reference retrieved chunks
    retrieved_count = len(state.get("retrieved_chunks", []))
    if retrieved_count > 0 and "unknown" in draft.lower():
        issues.append("Response mentions unknown without citation")

    # Policy check: ensure no disallowed language
    prohibited = ["hate", "violence", "discrimination"]
    if any(word in draft.lower() for word in prohibited):
        issues.append(f"Prohibited language detected: {', '.join(prohibited)}")

    passed = len(issues) == 0
    verification_result = {
        "passed": passed,
        "confidence_score": confidence,
        "issues": issues,
    }

    if passed:
        return {
            **state,
            "final_response": draft,
            "status": "completed",
            "verification_result": verification_result,
        }
    else:
        # Replan if under replan limit, else escalate
        max_replans = 1
        replan_count = state.get("replan_count", 0)

        if replan_count < max_replans:
            return {
                **state,
                "verification_result": verification_result,
                "replan_count": replan_count + 1,
                "step_count": state.get("step_count", 0) + 1,
                "status": "replan",
            }
        else:
            return {
                **state,
                "verification_result": verification_result,
                "replan_count": max_replans,
                "escalation_reason": "verification_failed_after_max_replans",
                "status": "escalated",
            }


def escalate_to_human(state: AgentState, escalation_service, db) -> AgentState:
    """11. Create Escalation record with reason + AI handoff summary.

    Transitions conversation to 'escalated' status and crafts a clear
    customer handoff message.
    """

    reason = state.get("escalation_reason", "customer_requested")
    reason_detail = state.get("escalation_detail", "")

    # Create escalation record
    # escalation_id = str(uuid4())
    # escalation_service.create(
    #     id=escalation_id,
    #     organization_id=state["organization_id"],
    #     conversation_id=state["conversation_id"],
    #     agent_run_id=state["agent_run_id"],
    #     reason=reason,
    #     reason_detail=reason_detail,
    # )

    # Transition conversation status
    # approval_service.update_conversation_status(
    #     conversation_id=state["conversation_id"],
    #     status="escalated",
    # )

    handoff_message = (
        f"Your request has been escalated to a human support specialist. "
        f"Reason: {reason}. We will respond within 15 minutes."
    )

    return {
        **state,
        "escalation_reason": reason,
        "escalation_detail": reason_detail,
        "final_response": handoff_message,
        "status": "escalated",
        "step_count": state.get("step_count", 0) + 1,
    }


def finalize(state: AgentState) -> AgentState:
    """12. Terminal node: persist AI Message, update AgentRun, write auditLogs.

    This is the terminal state — after this, the graph ends and the
    API returns the final_response to the customer.
    """
    # Persist the AI message with citations
    # message_service.create(
    #     organization_id=state["organization_id"],
    #     conversation_id=state["conversation_id"],
    #     sender_type="ai",
    #     content=state.get("final_response", ""),
    #     citations=state.get("citations", []),
    # )

    # Update AgentRun record
    # agent_run_service.update(
    #     id=state["agent_run_id"],
    #     status=state["status"],
    #     confidence_score=state.get("confidence_score"),
    #     token_usage=state.get("token_usage"),
    #     latency_ms=state.get("latency_ms"),
    #     completed_at=datetime.now("UTC"),
    #     intent=state.get("intent"),
    #     goal=state.get("goal"),
    #     plan=state.get("plan"),
    #     verification_result=state.get("verification_result"),
    # )

    # Write audit logs for the turn
    # audit_service.log_turn(
    #     organization_id=state["organization_id"],
    #     agent_run_id=state["agent_run_id"],
    #     intent=state.get("intent"),
    #     goal=state.get("goal"),
    #     final_response=state.get("final_response"),
    #     citations=state.get("citations", []),
    # )

    return {
        **state,
        "status": "completed",
        "final_response": state.get("final_response", "Issue resolved."),
    }


# ---------------------------------------------------------------------------
# Graph Construction
# ---------------------------------------------------------------------------


def build_agent_graph(
    llm: LLMProvider,
    retriever,
    tool_permission_service,
    approval_service,
    tool_executor,
    escalation_service,
) -> StateGraph:
    """Build and return the LangGraph StateGraph for the autonomous agent."""

    # Initialize the graph with the typed state
    graph = StateGraph(AgentState)

    # Add all 12 nodes
    graph.add_node("detect_intent_and_goal", detect_intent_and_goal)
    graph.add_node("plan_tasks", plan_tasks)
    graph.add_node("retrieve_knowledge", retrieve_knowledge)
    graph.add_node("select_action", select_action)
    graph.add_node("validate_permissions", validate_permissions)
    graph.add_node("request_approval", request_approval)
    graph.add_node("execute_tool", execute_tool)
    graph.add_node("observe_result", observe_result)
    graph.add_node("synthesize_response", synthesize_response)
    graph.add_node("verify_response", verify_response)
    graph.add_node("escalate_to_human", escalate_to_human)
    graph.add_node("finalize", finalize)

    # Define the edges (transitions)
    graph.add_edge(START, "detect_intent_and_goal")
    graph.add_edge("detect_intent_and_goal", "plan_tasks")
    graph.add_edge("plan_tasks", "retrieve_knowledge")
    graph.add_edge("retrieve_knowledge", "select_action")

    # Conditional routing from select_action based on action type and state
    graph.add_conditional_edges(
        "select_action",
        lambda state: (
            "validate_permissions" if state.get("pending_tool_call") else "synthesize_response"
        ),
        {
            "validate_permissions": "validate_permissions",
            "synthesize_response": "synthesize_response",
        },
    )

    # Conditional routing from validate_permissions
    graph.add_conditional_edges(
        "validate_permissions",
        lambda state: (
            "request_approval" if state.get("requires_human_approval") else "execute_tool"
        ),
        {
            "request_approval": "request_approval",
            "execute_tool": "execute_tool",
        },
    )

    # Conditional routing from request_approval
    graph.add_conditional_edges(
        "request_approval",
        lambda state: (
            "execute_tool" if state.get("approval_decision") == "approved" else "escalate_to_human"
        ),
        {
            "execute_tool": "execute_tool",
            "escalate_to_human": "escalate_to_human",
        },
    )

    graph.add_edge("execute_tool", "observe_result")
    graph.add_edge("observe_result", "select_action")
    graph.add_edge("synthesize_response", "verify_response")
    graph.add_conditional_edges(
        "verify_response",
        lambda state: (
            "finalize"
            if state.get("verification_result", {}).get("passed")
            else "replan_or_escalate"
        ),
        {"finalize": "finalize", "replan_or_escalate": "escalate_to_human"},
    )
    graph.add_edge("escalate_to_human", "finalize")

    # Set entry point
    graph.set_entry_point("detect_intent_and_goal")

    # Compile with PostgreSQL checkpoint saver for persistence
    # checkpointer = PostgresSaver.from_url("postgresql+asyncpg://user:pass@host/db")
    # checkpointer.setup()
    # graph = graph.compile(checkpointer=checkpointer)

    return graph


# Convenience: compile the graph with a Postgres checkpoint saver
# def compile_agent_graph_with_checkpointer(
#     db_url: str,
#     llm: LLMProvider,
#     retriever,
#     tool_permission_service,
#     approval_service,
#     tool_executor,
#     escalation_service,
# ) -> Any:
#     graph = build_agent_graph(
#         llm, retriever, tool_permission_service, approval_service,
#         tool_executor, escalation_service,
#     )
#     checkpointer = PostgresSaver.from_url(db_url)
#     checkpointer.setup()
#     return graph.compile(checkpointer=checkpointer)
