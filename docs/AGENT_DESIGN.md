# Autonomous Agent Design Document

**Project:** AegisSupport — Autonomous AI Customer Support SaaS  
**Orchestration Framework:** LangGraph (`StateGraph` + PostgreSQL Checkpointer)  
**Initial LLM Provider:** Groq (via `LLMProvider` abstraction)

---

## 1. Core Design Principles

1. **Stateful & Durable Execution:** Every conversation maps to a unique LangGraph `thread_id = "org:{organization_id}:conv:{conversation_id}"` persisted in PostgreSQL via `langgraph-checkpoint-postgres`.
2. **Structured Outputs for Control Flow:** Reasoning nodes (`detect_intent_and_goal`, `plan_tasks`, `select_action`, `verify_response`) return validated Pydantic schemas rather than brittle regex-parsed prose.
3. **Deterministic Security Boundary:** The LLM proposes tool calls; Python backend services (`ToolPermissionService`, `ApprovalService`, `ToolExecutor`) enforce tenant ownership, schema validation, SSRF rules, and human approval gates.
4. **Bounded Autonomy & Recovery:** Retries (`max_tool_retries = 2`, `max_replan_attempts = 1`, `max_steps = 8`) are strictly bounded in graph state to prevent infinite loops or runaway LLM spend.
5. **Provider Independence:** Graph nodes depend only on `LLMProvider` and `EmbeddingProvider` interfaces in `app/integrations/ai/`.

---

## 2. Provider-Independent AI Abstractions

### 2.1 `LLMProvider` Interface
```python
class LLMProvider(Protocol):
    async def generate(
        self,
        messages: list[LLMMessage],
        *,
        model: str,
        temperature: float = 0.2,
        max_tokens: int = 1024,
    ) -> LLMResponse: ...

    async def generate_structured(
        self,
        messages: list[LLMMessage],
        schema: type[TModel],
        *,
        model: str,
        temperature: float = 0.0,
    ) -> TModel: ...
```
- **Initial Implementation:** `GroqLLMProvider` using the official Groq Python client / LangChain-Groq adapter with automatic retry with exponential backoff on `429`/`5xx`.
- **Swap Mechanism:** Configured per-organization via `agent_configs.llm_provider` (`"groq"`) and `agent_configs.llm_model` (`"llama-3.3-70b-versatile"`).

### 2.2 `EmbeddingProvider` Interface
```python
class EmbeddingProvider(Protocol):
    @property
    def dimension(self) -> int: ...

    async def embed_query(self, text: str) -> list[float]: ...

    async def embed_batch(self, texts: list[str]) -> list[list[float]]: ...
```
- Supports pluggable adapters (e.g., OpenAI-compatible embeddings, HuggingFace/BGE inference endpoint, or local sentence-transformers) matching the `vector(1536)` column dimension configured for the deployment.

---

## 3. LangGraph State Schema (`AgentState`)

```python
class AgentState(TypedDict):
    organization_id: str
    conversation_id: str
    customer_id: str
    agent_run_id: str
    trigger_message_id: str
    user_message: str
    history: list[dict[str, str]]
    agent_config: dict[str, Any]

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
    approval_decision: str | None          # "approved" | "rejected"
    tool_observations: list[dict[str, Any]]

    # Recovery & Verification State
    retry_count: int
    replan_count: int
    step_count: int
    draft_response: str | None
    verification_result: dict[str, Any] | None
    confidence_score: float

    # Terminal Outcome
    escalation_reason: str | None          # matches escalations.reason enum
    escalation_detail: str | None
    final_response: str | None
    status: str                            # running | waiting_approval | completed | escalated | failed
```

---

## 4. LangGraph Workflow Diagram

```mermaid
flowchart TD
    Start([Start Turn]) --> Detect["1. detect_intent_and_goal"]
    Detect --> CheckHuman{"Customer asked<br/>for human?"}
    CheckHuman -- "Yes" --> Escalate["11. escalate_to_human"]
    CheckHuman -- "No" --> Plan["2. plan_tasks"]

    Plan --> NeedRAG{"Requires KB<br/>retrieval?"}
    NeedRAG -- "Yes" --> Retrieve["3. retrieve_knowledge"]
    NeedRAG -- "No" --> Select["4. select_action"]
    Retrieve --> Select

    Select --> ActionType{"Next action?"}
    ActionType -- "Call Tool" --> Validate["5. validate_permissions"]
    ActionType -- "Respond" --> Synthesize["9. synthesize_response"]
    ActionType -- "Escalate" --> Escalate

    Validate --> PermOK{"Backend policy<br/>& schema valid?"}
    PermOK -- "No" --> RecoverTool["Retry / Replan<br/>or Escalate"]
    RecoverTool -- "Retry <= max" --> Select
    RecoverTool -- "Exceeded" --> Escalate

    PermOK -- "Yes" --> NeedApprove{"requires_approval or<br/>risk_level == high?"}
    NeedApprove -- "Yes" --> ReqApprove["6. request_approval<br/>(LangGraph interrupt)"]
    NeedApprove -- "No" --> ExecTool["7. execute_tool"]

    ReqApprove --> ApprovalDecision{"Human Decision<br/>(Command resume)"}
    ApprovalDecision -- "Approved" --> ExecTool
    ApprovalDecision -- "Rejected / Expired" --> Escalate

    ExecTool --> Observe["8. observe_result"]
    Observe --> ToolOK{"Succeeded?"}
    ToolOK -- "Failed & retry < max" --> Select
    ToolOK -- "Failed & max reached" --> Escalate
    ToolOK -- "Succeeded & more steps" --> Select
    ToolOK -- "Succeeded & plan complete" --> Synthesize

    Synthesize --> Verify["10. verify_response"]
    Verify --> VerifyRoute{"Confidence &<br/>Groundedness OK?"}
    VerifyRoute -- "Pass" --> Finalize["12. finalize"]
    VerifyRoute -- "Retry (replan < max)" --> Plan
    VerifyRoute -- "Low confidence / policy fail" --> Escalate

    Escalate --> Finalize
    Finalize --> End([Persist & Return Response])
```

---

## 5. Node-by-Node Specification

| # | Node | Responsibility | Structured Output / Side Effect |
| :- | :--- | :--- | :--- |
| 1 | `detect_intent_and_goal` | Classifies customer intent (e.g., `billing_inquiry`, `order_status`, `bug_report`, `human_handoff`), extracts user goal, detects urgency/sentiment. | `IntentDetectionResult(intent, goal, needs_human, sentiment)` |
| 2 | `plan_tasks` | Builds a concise ordered step plan (`tasks`) and decides whether RAG retrieval is needed. Increments `step_count`. | `TaskPlan(requires_retrieval, steps[])` |
| 3 | `retrieve_knowledge` | Queries `RAGRetriever` (hybrid `pgvector` cosine + PostgreSQL FTS filtered strictly by `organization_id`) and attaches top-$k$ chunks + citations. | Populates `retrieved_chunks`, `citations` |
| 4 | `select_action` | Evaluates current plan step, KB chunks, and prior `tool_observations` to emit either a `ToolProposal(tool_slug, arguments, rationale)`, `ReadyToRespond`, or `EscalateProposal`. | `ActionDecision` |
| 5 | `validate_permissions` | **Deterministic Python gate (no LLM):** validates `tool_slug` exists in `org`, `is_enabled=True`, arguments match `input_schema`, conversation rate limit allows call, and flags `requires_human_approval`. | Sets `permission_check_passed`, `requires_human_approval` |
| 6 | `request_approval` | Persists `ToolExecution(status='pending_approval')` and `ApprovalRequest(status='pending')`, sets conversation to `waiting_approval`, and calls `langgraph.types.interrupt(...)`. | Suspends graph cleanly until resumed with `Command(resume=...)` |
| 7 | `execute_tool` | Calls `ToolExecutor` with `idempotency_key`, decrypts tool secrets in memory only, enforces SSRF & timeout guards, records `ToolExecution(status='succeeded'|'failed')`. | Appends tool result to `tool_observations` |
| 8 | `observe_result` | Inspects tool output/error, increments `retry_count` on transient failure, or advances `current_step_index` when step succeeds. | Updates `retry_count` or `current_step_index` |
| 9 | `synthesize_response` | Generates grounded customer reply using system prompt, persona, KB chunks (with inline `[citation]` markers), and tool observations. | Sets `draft_response` |
| 10 | `verify_response` | Runs structured verification checking groundedness, no fabricated tool outputs, tone/policy compliance, and assigns `confidence_score`. | `VerificationResult(passed, confidence_score, issues[])` |
| 11 | `escalate_to_human` | Creates `Escalation` record with reason + AI handoff summary, transitions conversation to `escalated`, and crafts a clear customer handoff message. | Sets `escalation_reason`, `final_response` |
| 12 | `finalize` | Persists AI `Message` with `citations`, updates `AgentRun` (`status`, `confidence_score`, `token_usage`, `latency_ms`), and writes `audit_logs`. | Terminal node |

---

## 6. RAG Architecture Details

1. **Ingestion Pipeline (Async Worker):**
   - Extract text -> Normalize whitespace & strip control characters -> Split using recursive markdown/paragraph-aware chunker (`chunk_size = 500` tokens, `overlap = 75` tokens) -> Batch embed via `EmbeddingProvider` -> Store in `document_chunks` with `organization_id`.
2. **Hybrid Retrieval (`retrieve_knowledge`):**
   - Generate query embedding via `EmbeddingProvider.embed_query()`.
   - Run tenant-isolated SQL combining `pgvector` cosine distance (`1 - (embedding <=> :q_emb)`) and PostgreSQL `ts_rank_cd` full-text score via Reciprocal Rank Fusion (RRF), selecting top $k = 5$ chunks above minimum similarity threshold (`0.35`).
3. **Citation Grounding:**
   - Each retrieved chunk carries `{document_id, title, chunk_id, score}`. The final `messages.citations` JSONB stores only citations actually referenced in `final_response`.

---

## 7. Human-in-the-Loop Approval & Resume Lifecycle

1. When `request_approval` calls `interrupt(payload)`, LangGraph checkpoints the exact `AgentState` to PostgreSQL and returns an interrupted state to `AgentRunnerService`.
2. `AgentRunnerService` updates `agent_runs.status = 'waiting_approval'` and `conversations.status = 'waiting_approval'`, posting a system/approval status message to the customer ("Your request requires review from a support specialist before proceeding.").
3. A human (`owner`, `admin`, or `agent`) reviews `approval_requests` in the Admin Dashboard and calls `POST /api/v1/organizations/{org_id}/approvals/{approval_id}/decision`.
4. `ApprovalService` validates RBAC, updates `approval_requests.status`, and triggers `AgentRunnerService.resume_approval(thread_id, decision)` passing `Command(resume={"decision": "approved" | "rejected", "reviewer_id": ...})`.
5. LangGraph resumes directly after `request_approval` -> either executes the approved tool (`executed_by_type = 'human_approved'`) or routes to `escalate_to_human`.
