# Development Plan - Post-MVP to Production

**Project:** AegisSupport - Autonomous AI Customer Support SaaS
**Plan owner:** Engineering
**Last updated:** 2026-12-13
**Status:** Active

This document is the single tracking board for work between the current MVP
(Phases 1-9 complete) and a production launch (Phases 10-13). It is meant to be
updated as items move, so it stays the source of truth alongside GitHub issues.

---

## 0. Chosen configuration (decided 2026-12-13)

| Decision | Choice | Why |
|---|---|---|
| Product architecture | **Multi-tenant SaaS** | Already implemented: every table is organization-scoped, RBAC exists, and tenant-isolation tests pass. A single-company build would throw away the core asset. |
| Frontend | **React + TypeScript** | Already built with Vite, React Router, TanStack Query, and Vitest. Moving to Angular is a full rewrite with no user-visible benefit. |
| Backend and AI | **FastAPI + LangGraph** | The live agent path, tool gate, approvals, and API contracts already run here. A .NET + Python split adds a second deploy target and an internal API with no product gain. |
| Target quality | **Production-oriented portfolio project** | Honest target for a small team: real tests, CI, security, observability, and a deployable stack, without pretending to have SOC 2, 24/7 on-call, or multi-region SLAs. Enterprise SaaS is an upgrade after a design partner commits. |
| First major priority | **Autonomous tool execution** | This is the differentiator. The product already answers questions; completing real actions safely (order lookup, address change, refund, ticket update) is what turns a chatbot into a support agent. Advanced RAG is table stakes, multi-agent is premature, and "complete SaaS" is an outcome, not a first task. |

**North star:** an AI support agent that can complete real support actions with
evidence, deterministic authorization, and human control.

**Priority order**

1. Safety baseline and CI (finish what is already in flight).
2. Deployable stack, secrets, Postgres tests, observability.
3. **Autonomous tool execution** with risk-based policy, idempotency, and evals.
4. Advanced RAG quality (hybrid retrieval, reranking, grounded refusals).
5. SaaS completeness (email, widget, ops depth, metering).
6. Multi-agent only if single-agent evals plateau.

**Explicit non-goals for now:** Angular/.NET rewrite, multi-agent orchestration,
billing integration, custom BI dashboards, and any paid infrastructure.

---

## 1. How to use this plan

- Every work item has an ID (`DP-xx`), a priority, a size, dependencies, and
  acceptance criteria.
- Status values: `Next`, `In progress`, `Planned`, `Backlog`, `Blocked`, `Done`.
- When an item starts, create a GitHub issue titled `[DP-xx] <feature>` and add
  the labels listed in section 8. Reference the issue in the commit message.
- Mark an item `Done` only when it meets the Definition of Done (section 7).

---

## 2. Current baseline

| Area | State |
|---|---|
| Auth, organizations, RBAC, tenant isolation | Done |
| Customer portal, conversations, feedback | Done |
| Knowledge base + RAG (text/markdown/csv) | Done |
| LangGraph agent workflow (live path) | Done |
| Tool registry, permissions, SSRF guard, approvals, escalations | Done |
| Staff inbox, human reply, resolve/assign | Done |
| Hands-free voice mode + server transcription fallback | Done |
| Backend tests (55), frontend tests (16), lint/build | Passing locally |
| GitHub Actions | `startup_failure` (account/repo level, not YAML) |
| Production hardening (rate limits, headers, body limits, DB pool) | Committed; staff chat/voice limits and header tests still open |
| Dead orchestration removal (`graph.py`/`agent_runner.py`) | Committed |
| Admin analytics backend | Done locally: KPI fixes, date windows, `AgentRun` persistence (uncommitted) |
| Admin dashboard UI | Done locally: Operations console (uncommitted) |
| Observability, evals, deployment, email | Not started |

**Recently landed (committed)**

| Change | State |
|---|---|
| Redis rate limiting with in-process fallback | Auth + customer portal; staff chat and voice still open |
| Security headers, body-size limit, DB pool, production config guards | Committed; header regression tests still open |
| Dead orchestration removed (`graph.py`, `agent_runner.py`) | Committed |
| Tenant-scoped admin analytics + escalation lifecycle | Committed |
| Error boundary, 404 route, development plan | Committed |

**Implemented locally, awaiting review and commit**

| Change | Files |
|---|---|
| Operations console + real KPIs + `AgentRun` persistence | `analytics_service`, `conversation_service`, `admin.py`, `schemas/analytics.py`, `DashboardPage.tsx`, `analyticsService.ts` |
| Analytics and dashboard tests | `tests/test_analytics.py`, `src/test/Dashboard.test.tsx` |

**Known defects still open**

1. Rate limiting is missing on staff chat send and voice transcription.
2. Security headers and body limits have no regression tests; CORS still uses
   `allow_methods=["*"]` / `allow_headers=["*"]`.
3. Tests run on SQLite while production runs PostgreSQL + pgvector.
4. CI does not enforce format, type, coverage, or dependency gates.
5. Tool autonomy is binary (auto vs approval); there is no per-tool policy,
   execution budget, retry policy, or evaluation set.

---

## 3. Priority legend

| Priority | Meaning |
|---|---|
| **P0** | Blocks any real-user or internet-facing deployment |
| **P1** | Needed for a credible production launch / operator usability |
| **P2** | Growth or depth work, can follow launch |

Size: **S** (<= 1 session), **M** (2-3 sessions), **L** (4+ sessions).

---

## 4. Milestones and sequencing

```text
M6  Safety Baseline        DP-01 DP-02 DP-03
M7  Deployment Ready       DP-04 DP-05 DP-10
M8  Admin Console          DP-07
M9  Engineering Quality    DP-06 DP-08
M10 Autonomous Agent       DP-16 DP-17
M11 Product Expansion      DP-09 DP-11 DP-12 DP-13
M12 Commercialization      DP-14 DP-15
```

Recommended order: finish the in-flight M6/M7 work, then **M10 (autonomous
tool execution), then M11**. Do not start M10 before M7, because autonomous
actions must run on a deployable, observable, tenant-tested stack. DP-06 and
DP-08 can run in parallel with M7.

---

## 5. Backlog

### M6 - Production Safety Baseline (P0)

| ID | Feature | Size | Depends on | Status |
|---|---|---|---|---|
| DP-01 | CI reliability and quality gates | M | - | Next |
| DP-02 | Redis rate limiting and abuse protection | M | DP-01 (recommended) | In progress |
| DP-03 | Security headers and cookie hardening | S | DP-01 (recommended) | In progress |

#### DP-01 - CI reliability and quality gates

**Problem:** GitHub Actions reports `startup_failure`, and the workflow does
not enforce formatting, types, coverage, or dependency scanning.

**Scope**
- Diagnose the Actions `startup_failure` (account/repo setting, billing, or
  workflow permission) and document the fix.
- CI: add `ruff format --check`, `pytest --cov` with a floor, frontend
  typecheck, and `pip-audit` / `npm audit` (non-blocking first, then blocking).
- Add a Postgres + pgvector service container job for DB-dependent tests.
- Keep runtime under ~10 minutes.

**Acceptance criteria**
- [ ] CI runs green on a pull request
- [ ] Formatting drift fails CI
- [ ] Coverage is reported and has a floor (start at 75%, raise later)
- [ ] Dependency scan runs and reports
- [ ] `startup_failure` root cause documented in the issue

#### DP-02 - Redis rate limiting and abuse protection

**Problem:** Login, registration, chat, and voice transcription have no
throttling, so credential stuffing and Groq quota burn are trivial.

**Scope**
- Atomic Redis counter with `INCR` + `EXPIRE` (or sliding window). *(done)*
- Limits for staff auth, customer auth, chat send, and voice transcribe.
  *(auth + customer portal done; staff chat and voice still open)*
- `429` using the existing error envelope plus `Retry-After`.
- Config knobs: `RATE_LIMIT_ENABLED`, per-route limits, window seconds. *(done)*
- Documented fail policy: auth fails open on Redis outage, paid AI calls fail
  closed or degrade with a clear message. *(in-process fallback implemented)*

**Remaining**
- Apply limits to staff conversation send (`conversations.py`).
- Apply limits to customer and staff voice transcription (`voice.py`).
- Include `retry_after_seconds` in the response headers, not only the body.
- Add a Redis-unavailable test for the in-process fallback.

**Acceptance criteria**
- [ ] Limits enforced per IP for auth and per identity for chat/voice
- [ ] `429` + `Retry-After` tested
- [ ] Normal traffic passes
- [ ] Redis outage behavior is tested and documented
- [ ] No schema changes

#### DP-03 - Security headers and cookie hardening

**Scope**
- Headers middleware: `X-Content-Type-Options`, `X-Frame-Options`,
  `Referrer-Policy`, `Permissions-Policy`, `Strict-Transport-Security`
  (production only). *(implemented; HSTS behind `ENABLE_HSTS`)*
- Force `refresh_cookie_secure=True`, `SameSite` appropriate for production,
  and validate this in `Settings` when `APP_ENV=production`. *(implemented)*
- Tighten CORS to explicit methods/headers in production. *(still open)*

**Remaining**
- Replace `allow_methods=["*"]` / `allow_headers=["*"]` with explicit values
  when `APP_ENV=production`.
- Add regression tests asserting headers on 2xx and 4xx responses.
- Add a test that production settings reject insecure cookies/debug/CORS `*`.

**Acceptance criteria**
- [ ] Headers present on success and error responses
- [ ] Production settings refuse insecure cookie configuration
- [ ] Tests cover both development and production settings

---

### M7 - Deployment Ready (P0)

| ID | Feature | Size | Depends on | Status |
|---|---|---|---|---|
| DP-04 | Production container stack and deployment runbook | L | DP-01, DP-02 | Planned |
| DP-05 | Secrets and environment hardening | M | DP-04 (recommended) | In progress |
| DP-10 | Postgres/pgvector test suite and tenant pen-test matrix | M | DP-01 | Planned |

#### DP-04 - Production container stack and deployment runbook

**Scope**
- Multi-stage backend image (non-root, no `--reload`, no bind mounts,
  healthcheck, pinned dependencies).
- Worker image with a real process model.
- Frontend production build served by Nginx; reverse proxy for `/api`; TLS.
- Compose `prod` profile or equivalent; no default DB/Redis creds; DB/Redis not
  publicly exposed.
- Alembic migration job/entrypoint before app start.
- `docs/DEPLOYMENT.md`: deploy, rollback, backup, restore, smoke test.

**Acceptance criteria**
- [ ] Stack builds and starts from a clean checkout
- [ ] Readiness passes and migrations run once
- [ ] No secrets in images or compose
- [ ] Backup and restore are exercised once
- [ ] Runbook reviewed end to end

#### DP-05 - Secrets and environment hardening

**Scope**
- Move secrets out of `.env` files for deployed environments (platform secret
  store or mounted secret). *(still open)*
- Add production validators for required secrets, debug off, docs off.
  *(implemented: debug off, secure cookies, no wildcard CORS, HMAC-only JWT)*
- Document key rotation for JWT and encryption keys. *(still open)*
- Remove development defaults from production paths. *(partially done)*

**Remaining**
- Wire a platform secret store for deployed environments.
- Document and rehearse JWT/encryption key rotation.
- Remove the dev JWT fallback from any non-test import path.

**Acceptance criteria**
- [ ] App refuses to boot in production with missing/weak secrets
- [ ] Rotation procedure documented and tested on a staging copy
- [ ] No secret values in logs or error responses

#### DP-10 - Postgres/pgvector test suite and tenant pen-test matrix

**Scope**
- Run DB tests against real PostgreSQL + pgvector in CI.
- Add a matrix test hitting every tenant-scoped endpoint with org A and org B
  credentials, asserting `403`/`404` and no data leakage.
- Add prompt-injection regression cases for the tool gate.

**Acceptance criteria**
- [ ] CI has a Postgres-backed test job
- [ ] Every route in the isolation matrix is covered
- [ ] Vector search isolation is proven against pgvector
- [ ] Prompt-injection cases fail closed

---

### M8 - Admin Analytics and Operations Console (P1, implemented locally)

| ID | Feature | Size | Depends on | Status |
|---|---|---|---|---|
| DP-07 | Admin analytics and audit console | M | DP-04, DP-10 | In review |

**Why now:** it is Phase 10 in the roadmap, the backend is scaffolded, and it
makes existing data (conversations, CSAT, escalations, approvals, audit logs)
useful to operators.

**Already done**
- Admin router enabled at `/organizations/{org_id}/analytics` and
  `/organizations/{org_id}/audit-logs`.
- `admin.py` cleaned up: typed `OrgContext`, removed duplicate health routes.
- Agent-performance query fixed (`AgentRun.started_at`, labeled counts).

**Scope - backend (remaining)**
- Fix the KPI defects:
  - correct resolution status (`resolved`), not `completed`
  - honor `from_date` / `to_date` in the overview
  - real date-bucketed 30-day volume series
  - real tool success rate from `tool_executions`
- Persist an `AgentRun` per live turn (table exists, no migration).
- Replace `response_model=dict` with typed schemas.

**Scope - frontend (not started)**
- Rebuild `DashboardPage` with KPI cards (conversations, AI resolution rate,
  escalation rate, CSAT, avg latency, pending approvals), a 30-day volume
  chart (CSS/SVG, no new dependency), queue links, and an audit log table with
  filters and pagination.
- Loading, error, and empty states; viewer-and-above access only.

**Out of scope:** run-trace inspector, real-time updates, CSV export.

**Acceptance criteria**
- [ ] KPIs match a seeded database; no always-zero metrics
- [ ] Date range changes results
- [ ] Cross-tenant access denied
- [ ] `AgentRun` rows exist after a live turn
- [ ] Dashboard renders for `viewer` with proper states
- [ ] Full test/lint/build suite passes
- [ ] No DB migration required

---

### M9 - Engineering Quality (P1)

| ID | Feature | Size | Depends on | Status |
|---|---|---|---|---|
| DP-06 | Code quality hardening | M | DP-01 | In progress |
| DP-08 | Observability and evaluation suite | L | DP-04 | Planned |

#### DP-06 - Code quality hardening

**Scope**
- Decide and act on `ai/graph.py` + `ai/agent_runner.py`: wire in or delete.
  *(deleted)*
- Extract the duplicated agent-reply logic shared by `support.py` and
  `conversations.py`. *(still open)*
- Add mypy (or pyright) config and fix `Any` leaks in admin/approvals/executor.
  *(still open; admin cleaned up)*
- Split the four oversized modules (`conversation_service.py`,
  `useVoiceConversation.ts`, `ToolsPage.tsx`, and the agent graph).
  *(still open)*
- Compile the LangGraph workflow once instead of per turn. *(still open)*
- Fix stale docstrings (for example `get_or_create_customer`). *(still open)*
- Format `support.py` so `ruff format --check` passes. *(still open)*

**Acceptance criteria**
- [x] No dead orchestration code imported only by itself
- [ ] Type checking runs in CI
- [ ] Duplicated turn logic exists in one place
- [ ] No module over ~400 lines without a documented reason
- [ ] `ruff format --check` clean

#### DP-08 - Observability and evaluation suite

**Scope**
- Error tracking (Sentry or equivalent) for backend and frontend.
- Prometheus metrics: request latency, error rate, LLM latency/tokens,
  RAG hit rate, tool failure rate, queue depth.
- Correlate HTTP request -> `agent_run_id` -> tool executions in logs.
- `tests/evals/` golden dataset: groundedness, citation accuracy,
  refusal/escalation correctness.
- Alerts for 5xx rate, LLM failure rate, and readiness failures.

**Acceptance criteria**
- [ ] A failed agent turn is traceable end to end from one request ID
- [ ] Eval suite runs deterministically in CI
- [ ] Dashboards and alert rules documented
- [ ] No PII in telemetry

---

### M10 - Autonomous Tool Execution (P1, first major product priority)

| ID | Feature | Size | Depends on | Status |
|---|---|---|---|---|
| DP-16 | Risk-based autonomous tool execution | L | DP-02, DP-04, DP-08, DP-10 | Next |
| DP-17 | Advanced RAG and grounded-answer evals | M | DP-08, DP-10 | Planned |

#### DP-16 - Risk-based autonomous tool execution

**Problem:** tools exist, but the agent can only suggest or wait for a human
approval. There is no policy for which tools may run automatically, no execution
budget, no retry/idempotency contract, and no eval set proving the agent picks
the right tool with the right arguments. Without that, "autonomous" means
"unsafe", and "approval-only" means "not autonomous".

**Scope**
- Add `autonomy_mode` per tool: `suggest`, `approve`, `auto`. Default high-risk
  tools to `approve`; only low-risk read/update tools may be `auto`.
- Add an org-level policy: allowed tools, per-conversation action budget,
  per-tool rate limit, and a kill switch.
- Make execution deterministic: schema validation, ownership checks,
  idempotency key, timeout, bounded retries, and a ledger row before and after.
- Verify after execution: never claim success unless the ledger says
  `succeeded`; surface partial failures and compensation notes.
- Route approvals to a queue with expiry, assignee, reason, and audit trail.
- Add a golden eval set (30-50 scenarios) for tool selection, argument
  correctness, false-execution rate, and refusal behavior.
- Metrics: tool success rate, p95 latency, approval rate, auto-execution rate,
  actions per conversation.

**Acceptance criteria**
- [ ] Low-risk actions run without approval; high-risk actions still require it
- [ ] Zero cross-tenant or unauthorized executions in the tenant test matrix
- [ ] Every execution is idempotent and has before/after audit rows
- [ ] The reply claims completion only when the execution succeeded
- [ ] Eval thresholds are met and run in CI
- [ ] Kill switch stops autonomous actions without a deploy

#### DP-17 - Advanced RAG and grounded-answer evals

**Problem:** retrieval works, but quality is unmeasured. There is no hybrid
search, reranker, freshness signal, or refusal eval, so answers can be stale or
unsupported and nobody notices.

**Scope**
- Hybrid retrieval (keyword + vector) with a reranker and per-tenant filters.
- Document versioning/freshness and citation-to-chunk integrity.
- Explicit "not enough information" behavior and escalation when grounding fails.
- Eval set for answer accuracy, citation precision, and refusal correctness.

**Acceptance criteria**
- [ ] Hybrid retrieval beats vector-only on the eval set
- [ ] Every factual claim maps to a citation or is refused
- [ ] Stale documents are excluded or flagged
- [ ] RAG evals run in CI with a recorded score

---

### M11 - Product Expansion (P2)

| ID | Feature | Size | Depends on | Status |
|---|---|---|---|---|
| DP-09 | Email lifecycle (verify, reset, invite) | M | DP-04 | Planned |
| DP-11 | Embeddable website widget | L | DP-03, DP-10 | Backlog |
| DP-12 | Async ingestion and PDF support | M | DP-08 | Backlog |
| DP-13 | Support ops depth (SLA, assignment, canned replies) | M | DP-07 | Backlog |

#### DP-09 - Email lifecycle

- Email provider abstraction with a console/SMTP dev driver.
- Registration verification, password reset with single-use tokens, and member
  invitations for users without accounts.
- Rate-limit and expire tokens; audit every send.

**Acceptance criteria:** full reset/verify/invite flows work in dev and a
configured provider, tokens are single-use, and no email content leaks secrets.

#### DP-11 - Embeddable widget

- Public, domain-allowlisted embed script.
- Tenant-scoped anonymous or authenticated session bootstrap.
- CSP/iframe and origin validation; abuse limits.
- Accessibility and mobile layout.

**Acceptance criteria:** a demo page embeds the widget, sessions are isolated
per tenant, and allowed origins are enforced server-side.

#### DP-12 - Async ingestion and PDF support

- Real queue/worker (Redis-backed) for document parsing, chunking, embedding.
- PDF text extraction with size/type/magic-byte validation.
- Status transitions `pending -> processing -> indexed/failed` with retries.

**Acceptance criteria:** a large PDF ingests without blocking a request, and
failed jobs are retryable and visible.

#### DP-13 - Support ops depth

- SLA timers and breach warnings.
- Assignment rules and round-robin/owner load.
- Canned replies/macros and tags.

**Acceptance criteria:** SLA state is visible in the inbox, assignment is
deterministic, and macros are tenant-scoped.

---

### M12 - Commercialization (P2, optional)

| ID | Feature | Size | Depends on | Status |
|---|---|---|---|---|
| DP-14 | Data lifecycle and privacy | M | DP-04 | Backlog |
| DP-15 | Usage metering and billing hooks | L | DP-08 | Backlog |

- DP-14: export/delete per customer, retention policy, PII redaction in logs,
  audit-log retention.
- DP-15: per-tenant token/audio usage counters, quotas, and billing hooks.

---

## 6. Risks and mitigations

| Risk | Impact | Mitigation | Owner |
|---|---|---|---|
| GitHub Actions `startup_failure` | No automated gate | Fix in DP-01 before other work | Repo owner |
| Groq free tier tightens 2026-12-14 | Chat/voice may hit hard caps | DP-02 limits, DP-08 usage metrics, provider abstraction | Engineering |
| Tests use SQLite, prod uses pgvector | Prod-only bugs | DP-10 Postgres CI job | Engineering |
| Single LLM provider | Outage = no AI replies | Provider abstraction + fallback in DP-08 | Engineering |
| No email provider | No self-serve recovery | DP-09 with console/SMTP dev driver | Product |
| Dead agent orchestration | Maintenance hazard | Removed in DP-06; keep the live `workflow.py` path | Engineering |
| Autonomous tool execution | Wrong action, duplicate refund, tenant leak | DP-16: risk policy, idempotency, budgets, kill switch, eval gates | Engineering |
| Unmeasured RAG quality | Stale or unsupported answers | DP-17: hybrid retrieval, freshness, refusal evals | Engineering |
| Scope creep into multi-agent / billing | Delays the differentiator | Treat as non-goals until DP-16 and DP-17 ship | Product |

---

## 7. Definition of Done

A work item is Done only when all of these hold:

- [ ] Acceptance criteria met
- [ ] Backend: `ruff check`, `ruff format --check`, `pytest` pass
- [ ] Frontend: `npm run lint`, `npm test`, `npm run build` pass
- [ ] Tenant isolation test added/updated for new data paths
- [ ] No secrets, keys, or tokens in code, logs, or fixtures
- [ ] Public API changes documented in `docs/API_DESIGN.md` (or the PR notes)
- [ ] Migration included if schema changed, and reversible
- [ ] README or relevant docs updated
- [ ] Manual smoke check recorded in the issue

---

## 8. Tracking conventions

**GitHub labels**
`area:backend`, `area:frontend`, `area:security`, `area:infra`,
`area:docs`, `priority:P0`, `priority:P1`, `priority:P2`,
`status:next`, `status:blocked`, `status:done`.

**Issues**
Title: `[DP-xx] <feature>`. Link the plan section and list acceptance criteria
as task checkboxes.

**Branches**
`feat/dp-xx-short-name`, `fix/dp-xx-short-name`, `chore/dp-xx-short-name`.

**Commits**
`type(scope): summary` with `Refs #N` for partial work and `Fixes #N` to close.
Example: `feat(analytics): correct KPIs and enable admin router` + `Fixes #7`.

---

## 9. Immediate next actions

1. Review and commit the operations-console work as
   `feat(analytics): add operations console and fix KPI metrics`.
2. Finish DP-02 gaps: staff chat send, customer/staff voice transcription,
   `Retry-After` response header, Redis-outage fallback test.
3. Finish DP-03 gaps: header regression tests, explicit production CORS
   methods/headers.
4. DP-01: fix the Actions `startup_failure` and add format/type/coverage/
   dependency gates.
5. DP-04/DP-05/DP-10: production images, migration job, secret store, runbook,
   and a Postgres + pgvector CI job.
6. DP-08: structured logs, request IDs, per-tool metrics, and the eval harness.
7. DP-16: implement risk-based autonomy, idempotency, and the tool eval set.
8. DP-17: hybrid retrieval, reranking, and grounded-answer evals.

Create GitHub issues for DP-01, DP-02, DP-03, DP-07, DP-16, and DP-17, then
link each issue back to this plan.
