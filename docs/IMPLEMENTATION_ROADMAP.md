# Implementation Roadmap

**Project:** AegisSupport — Autonomous AI Customer Support SaaS  
**Delivery Model:** Strict Phased Delivery (Phase 0 through Phase 13)

---

## 1. Phase Dependency Flow

```mermaid
flowchart LR
    P0["Phase 0:<br/>Architecture & Docs"] --> P1["Phase 1:<br/>Repo & Dev Setup"]
    P1 --> P2["Phase 2:<br/>DB & Auth"]
    P2 --> P3["Phase 3:<br/>Orgs & Tenants"]
    P3 --> P4["Phase 4:<br/>Conversations"]
    P3 --> P5["Phase 5:<br/>KB & RAG"]
    P4 --> P6["Phase 6:<br/>LangGraph Runtime"]
    P5 --> P6
    P6 --> P7["Phase 7:<br/>Tool Registry"]
    P7 --> P8["Phase 8:<br/>Autonomous Workflows"]
    P8 --> P9["Phase 9:<br/>Approvals & Escalations"]
    P9 --> P10["Phase 10:<br/>Admin Dashboard"]
    P10 --> P11["Phase 11:<br/>Observability & Evals"]
    P11 --> P12["Phase 12:<br/>Security Hardening"]
    P12 --> P13["Phase 13:<br/>Deployment"]
```

---

## 2. Detailed Phase Breakdown & Acceptance Criteria

### Phase 0: Architecture and Documentation *(Current Phase)*
- **Scope:** Author `PRODUCT_REQUIREMENTS.md`, `ARCHITECTURE.md`, `DATABASE_DESIGN.md`, `AGENT_DESIGN.md`, `API_DESIGN.md`, `SECURITY_DESIGN.md`, and `IMPLEMENTATION_ROADMAP.md`.
- **Acceptance Criteria:** All 7 docs complete, internally consistent, and approved before any application code is written.

### Phase 1: Repository and Development Environment Setup
- **Scope:** Initialize `backend/` (FastAPI skeleton, `requirements.txt`, Pydantic `Settings`, structured logging, `/api/v1/health`), `frontend/` (Vite + React + TypeScript + Tailwind CSS + React Router + TanStack Query + RHF + Zod), `docker-compose.yml` (PostgreSQL 16 with `pgvector`, Redis, backend, worker, frontend), `.env.example`, and CI skeleton (GitHub Actions running Pytest + Vitest + linters).
- **Acceptance Criteria:** `docker compose up` starts Postgres (`pgvector` enabled), Redis, FastAPI (`/api/v1/health` returns `200`), and Vite dev server; baseline Pytest and Vitest pass.

### Phase 2: Database and Authentication
- **Scope:** Alembic setup; initial models/migrations for `organizations`, `users`, `org_memberships`, `user_sessions`; Argon2id password hashing; JWT access tokens + HttpOnly refresh token cookie rotation & reuse detection; `/api/v1/auth/*` endpoints; Frontend Auth feature (`login`, `register`, protected routes, token refresh interceptor).
- **Acceptance Criteria:** Register/login/refresh/logout flows work end-to-end; replaying a rotated refresh token revokes the session; Pytest & Vitest auth tests pass.

### Phase 3: Organization and Tenant Management
- **Scope:** `OrganizationService`, `OrgMembershipRepository`, tenant dependency guard `require_org_membership`, RBAC enforcement (`owner`, `admin`, `agent`, `viewer`), `/api/v1/organizations/*` and member management endpoints, `audit_logs` foundation, and Frontend organization switcher, settings, and member management UI.
- **Acceptance Criteria:** Cross-tenant requests return `403`/`404`; RBAC matrix tests pass for every role; audit log entries are recorded on membership changes.

### Phase 4: Customer Conversations
- **Scope:** `customers`, `conversations`, `messages`, `conversation_feedback` models & migrations; Customer Portal session endpoint (`POST /portal/{org_slug}/sessions`); Portal & Admin conversation/message endpoints; Frontend Customer Support Portal chat view, history list, feedback form, and Admin conversation inbox (human agent reply).
- **Acceptance Criteria:** Customers can start sessions, send messages, view history, and submit 1–5 star feedback strictly isolated to their `organization_id` and `customer_id`.

### Phase 5: Knowledge Base and RAG
- **Scope:** `documents` and `document_chunks` (`vector(1536)` + HNSW index + GIN FTS index) migrations; safe file upload validation (magic bytes, size limits, sanitized storage keys); Redis-backed Python background worker for parsing (`PDF`/`TXT`/`MD`/`CSV`), chunking, and embedding via `EmbeddingProvider` abstraction; hybrid `pgvector` + FTS `RAGRetriever`; `/api/v1/organizations/{org_id}/documents/*` & `/knowledge/search`; Frontend KB management & search test UI.
- **Acceptance Criteria:** Uploaded documents transition `pending -> processing -> indexed`; similarity search strictly filters by `organization_id`; malformed/disallowed files are rejected cleanly.

### Phase 6: LangGraph Agent Runtime
- **Scope:** `agent_configs` and `agent_runs` models & migrations; `LLMProvider` abstraction + `GroqLLMProvider` implementation; LangGraph `StateGraph` with `langgraph-checkpoint-postgres` persistence; initial nodes (`detect_intent_and_goal`, `plan_tasks`, `retrieve_knowledge`, `synthesize_response`, `finalize`); wiring customer messages to trigger `AgentRunnerService` and return citation-grounded responses; Frontend Agent Config page.
- **Acceptance Criteria:** Customer questions trigger stateful `AgentRun` persisted in PostgreSQL, retrieve tenant KB chunks, and return grounded answers with citations via Groq (mockable in CI tests).

### Phase 7: Tool Registry and Execution
- **Scope:** `tools` and `tool_executions` models & migrations; symmetric encryption for `auth_config_encrypted`; SSRF/egress guard; strict JSON Schema input validator; `ToolPermissionService` and `ToolExecutor` with idempotency keys and timeouts; `/api/v1/organizations/{org_id}/tools/*` including `/test`; Frontend Tool Registry & tester UI.
- **Acceptance Criteria:** Tools validate schemas strictly, block private/metadata IPs (SSRF tests pass), never return decrypted credentials in API responses, and log executions.

### Phase 8: Autonomous Workflows
- **Scope:** Complete remaining LangGraph reasoning & verification nodes (`select_action`, `validate_permissions`, `observe_result`, `verify_response`), conditional routing, bounded retry/replan recovery (`max_tool_retries`, `max_replan_attempts`, `max_steps`), and structured output enforcement for all control decisions.
- **Acceptance Criteria:** Multi-step troubleshooting flows execute low-risk tools autonomously, retry transient tool failures within bounds, verify groundedness before replying, and record full `plan` + `verification_result` in `agent_runs`.

### Phase 9: Human Approval and Escalation
- **Scope:** `approval_requests` and `escalations` models & migrations; LangGraph `request_approval` (`interrupt()`) and `escalate_to_human` nodes; `ApprovalService` resume via `Command(resume=...)`; worker job to expire stale approvals; `/api/v1/organizations/{org_id}/approvals/*`, `/escalations/*`, and `/portal/{org_slug}/conversations/{id}/escalate`; Frontend approval queue & escalation workbench.
- **Acceptance Criteria:** High-risk/`requires_approval` tools pause graph execution and resume deterministically upon human approval or escalate on rejection; customers can request human support at any time.

### Phase 10: Admin Dashboard
- **Scope:** Analytics aggregation queries & `/api/v1/organizations/{org_id}/analytics/*` and `/audit-logs`; Frontend unified Admin Console integrating KPI overview cards, AI resolution/escalation/CSAT charts, agent run trace inspector (`agent_runs` + `tool_executions`), escalation & approval badges, and audit log viewer.
- **Acceptance Criteria:** Admin dashboard loads real tenant metrics with loading/error states, responsive layout, and full drill-down into agent run traces.

### Phase 11: Observability and Evaluation
- **Scope:** Request/correlation ID propagation across API, LangGraph runs, and background workers; Prometheus/structured telemetry metrics (latency, token usage, RAG hit rates, tool failure rates); automated AI evaluation suite in `tests/evals/` (groundedness, citation accuracy, refusal/escalation correctness using golden datasets).
- **Acceptance Criteria:** Evaluation test suite runs deterministically against mocked/recorded fixtures and optional live Groq eval mode; structured logs correlate HTTP requests to `agent_run_id`.

### Phase 12: Security Hardening
- **Scope:** Redis sliding-window rate limiting on auth, portal sessions, and chat endpoints; strict CORS and security headers middleware; prompt injection & output leakage regression tests; cross-tenant penetration test suite covering every endpoint and vector query; dependency vulnerability scan (`pip-audit`, `npm audit`).
- **Acceptance Criteria:** Zero critical/high vulnerabilities; full cross-tenant isolation, SSRF, prompt-injection tool-bypass, and RBAC regression suites pass in CI.

### Phase 13: Deployment
- **Scope:** Production multi-stage Dockerfiles (`backend`, `worker`, `frontend` served via Nginx/CDN or reverse proxy), Alembic migration entrypoint/job, health/readiness probes (`/health`, `/health/ready`), CI/CD pipeline (`test -> build -> scan -> migrate -> deploy`), and `docs/DEPLOYMENT.md` runbook with backup/restore procedures for PostgreSQL + `pgvector`.
- **Acceptance Criteria:** Production container stack builds cleanly, passes readiness checks, runs migrations safely, and documentation enables reproducible deployment from scratch.
