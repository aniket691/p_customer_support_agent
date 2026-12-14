# Product Backlog - AegisSupport

**Last updated:** 2026-12-14
**Companion document:** `docs/DEVELOPMENT_PLAN.md` (engineering plan, DP-xx IDs)
**Purpose:** define what exists today, where the product is going, and the
user stories that close the gap. This is the product view; the development plan
is the delivery view.

How the two documents relate:

- `DEVELOPMENT_PLAN.md` = milestones, technical scope, acceptance criteria for
  engineering work (`DP-01` ... `DP-17`).
- This document = personas, jobs, epics, and user stories (`US-*`) that map to
  those DP items, plus product gaps the plan does not yet name.

One story = one GitHub issue = one branch = one reviewable change. A story is
`Done` only under the Definition of Done in `DEVELOPMENT_PLAN.md` section 7.

---

## 1. Product definition

### 1.1 Vision

> An AI support agent that completes real support actions with evidence,
> deterministic authorization, and human control.

AegisSupport is not a chat widget with a knowledge base. The differentiator is
**safe autonomy**: the agent can look up an order, change an address, issue a
refund, or update a ticket, and every one of those actions is authorized by
backend policy, recorded in a ledger, and reversible or explainable to a human.

### 1.2 Personas

| Persona | Who they are | Primary jobs |
|---|---|---|
| **Customer** | End user of a tenant's product, often unauthenticated | Get an answer, track a ticket, talk to a human when the bot fails |
| **Support agent** | Front-line staff in the inbox | Triage, reply, approve agent-proposed actions, resolve tickets |
| **Support lead / owner** | Admin of the tenant workspace | Configure the agent, monitor quality, manage members and tools |
| **Integrator** | Developer at the tenant | Register tools/webhooks, map schemas, test execution |
| **Security reviewer** | Evaluates the product before purchase | Prove tenant isolation, auditability, and data handling |

### 1.3 Jobs to be done

1. "When a customer asks something covered by our docs, I want a correct,
   cited answer without waiting for an agent."
2. "When the answer requires an action, I want the agent to do it, not open a
   ticket for a human to copy-paste."
3. "When the action is risky, I want a human to approve it with full context,
   and I want that decision audited."
4. "When the agent is unsure, I want it to escalate instead of inventing an
   answer or claiming it fixed something."
5. "When quality drops, I want to see which conversations, tools, or documents
   caused it and fix them without a deploy."
6. "When I embed this on my site, I want it isolated from every other tenant
   and abuse-resistant."

### 1.4 Product principles

1. **The LLM never authorizes its own actions.** Python policy decides; the
   model only proposes.
2. **Evidence before confidence.** A factual claim needs a retrieved source; a
   completion claim needs a succeeded ledger row.
3. **Tenant isolation is a hard invariant**, not a filter added per endpoint.
4. **Human control is a feature**, not a fallback: approvals, kill switch,
   escalation, and audit are part of the product.
5. **Measure quality or it does not exist.** Tool selection, groundedness, and
   refusal behavior belong in CI.
6. **No vanity metrics.** Every dashboard number must drive an action.

### 1.5 Success metrics

| Metric | Definition | Target (v1.0) |
|---|---|---|
| AI resolution rate | Conversations resolved without human reply / all conversations | >= 50% on the demo corpus |
| Grounded answer rate | Answers with valid citations / factual answers | >= 95% |
| False execution rate | Actions claimed succeeded but ledger not `succeeded` | **0** |
| Tool success rate | `succeeded` / all executions | >= 97% |
| Escalation precision | Correct escalations / all escalations (sampled) | >= 90% |
| CSAT | Average post-resolution rating | >= 4.2 / 5 |
| Turn latency (p95) | Message API end to end | <= 6 s |
| Approval turnaround | Median time to approve/reject | <= 15 min in business hours |

### 1.6 Non-goals (until v1.0 ships)

Multi-agent orchestration, billing integration, custom BI, mobile apps, voice
telephony/IVR, Angular or .NET rewrites, paid infrastructure, SOC 2.

---

## 2. Current state audit

Verified against code, routes, migrations, and tests on 2026-12-14. "Shipped"
means implemented and exercised locally; it does not mean deployed.

### 2.1 Shipped capabilities

| Domain | What works | Evidence |
|---|---|---|
| **Tenancy & auth** | Register, login, refresh rotation, logout, `/me`; org membership with `owner/admin/agent/viewer`; JWT + Argon2; tenant-scoped queries | `api/v1/auth.py`, `services/auth_service`, `core/dependencies.py` |
| **Customer portal** | Separate customer identity and session; ticket list/create/detail; messaging; CSAT feedback; escalation | `api/v1/support.py`, `conversations.py`, `features/support/*` |
| **Conversations** | Lifecycle status, priority, assignment, human reply, resolve, escalation lifecycle | `models/conversation.py`, `services/conversation_service.py` |
| **Knowledge base** | Text/Markdown/CSV upload (2 MB cap), chunking, local hashing embeddings, pgvector storage, retrieval, list/get/delete | `api/v1/knowledge.py`, `services/knowledge*` |
| **Agent workflow** | Live LangGraph path: plan, retrieve, draft, verify grounding, tool proposal, refusal/escalation; `AgentRun` persisted per turn (uncommitted) | `ai/workflow.py`, `services/conversation_service.py` |
| **Tool gate** | Registry CRUD, encrypted outbound auth, JSON-schema validation, SSRF guard, timeouts, risk level, `requires_approval`, idempotency key with unique constraint, execution ledger | `api/v1/tools.py`, `models/tool.py`, `models/tool_execution.py` |
| **Approvals & escalations** | Approve/reject with TTL, reason, reviewer, payload preview; escalation queue; audit log | `services/approval_service`, `api/v1/approvals.py` |
| **Voice** | Browser speech recognition plus server transcription fallback (`whisper-large-v3-turbo`), hands-free loop | `components/voice/*`, `hooks/useVoiceConversation.ts`, `api/v1/voice.py` |
| **Operations console** | KPI cards, 7/30/90-day windows, 31-day volume chart, agent quality, audit table with filters/pagination (uncommitted) | `features/organizations/DashboardPage.tsx`, `services/analytics_service` |
| **Hardening** | Redis fixed-window limits on auth and customer writes, security headers, body-size limit, DB pool, production config guards, error boundary, 404 route | `core/rate_limit.py`, `core/middleware.py`, `core/config.py` |
| **Tests** | 55 backend, 16 frontend, lint/format/build clean locally | `backend/tests/`, `frontend/src/test/` |

### 2.2 Partial capabilities

| Capability | What is missing |
|---|---|
| Rate limiting | Staff chat send and voice transcription are unthrottled; no `Retry-After` header; Redis-outage fallback untested |
| Security headers | No regression tests on 2xx/4xx; CORS still `allow_methods=["*"]` / `allow_headers=["*"]` |
| Agent configuration | `AgentConfig` model and migration exist, but there is **no API and no UI**; prompt/model/config cannot be changed per tenant |
| Autonomy | Binary `requires_approval` only: no `suggest`, no per-tool policy, no action budget, no kill switch, no post-execution verification |
| Approval expiry | `expire_stale()` exists but **no caller or scheduler invokes it**; approvals can stay pending forever |
| Analytics | No CSV export, run-trace inspector, or real-time updates (explicitly out of DP-07 scope) |
| Voice | Only manually tested in Chrome/Edge; no audio storage, no transcription eval, no fallback provider |
| Ingestion | Synchronous, text-only, no PDF, no job status or retries |
| Worker | `workers/main.py` is a health-check loop, not a job processor |
| CI | Workflow reports `startup_failure`; no format, type, coverage, dependency, or Postgres gates |

### 2.3 Not built

- Email lifecycle: verification, password reset, invitations, notifications.
- Embeddable website widget with origin allowlisting.
- Async ingestion and PDF support.
- SLA timers, assignment rules, canned replies, tags, inbox search.
- Observability: tracing, metrics, error tracking, alerting.
- Evaluation harness: tool-selection, groundedness, refusal, RAG quality.
- Dark launch/deployment: production images, secret store, migration job,
  runbook, Postgres+pgvector CI, tenant isolation matrix.
- Privacy: export, deletion, retention, PII redaction.
- Metering and billing hooks.
- Streaming responses (SSE) for perceived latency.

### 2.4 Defects found during this audit

1. **Approval TTL is never enforced automatically.** `expire_stale` has no
   caller, so a stale approval keeps its tool execution blocked indefinitely.
2. **Agent behavior is not configurable.** The model exists but is unused; every
   tenant runs the hard-coded workflow.
3. **Frontend placeholder folders** (`agent-management`, `analytics`,
   `escalations`, `knowledge-base`) contain only `.gitkeep` and mislead readers.
4. **Worker is a stub**, so any future queue work has no runtime.
5. **Tests run on SQLite**, while production is PostgreSQL + pgvector; vector
   and locking behavior is unproven.
6. **No `AgentConfig` CRUD** means the tools/prompt shown in the UI cannot be
   scoped per agent, only per organization.

---

## 3. Epic map

| Epic | Name | Maps to | Release | Priority |
|---|---|---|---|---|
| EP-01 | Safety and abuse baseline | DP-01, DP-02, DP-03 | R0 | P0 |
| EP-02 | Deployable production stack | DP-04, DP-05 | R0 | P0 |
| EP-03 | Isolation proof and test depth | DP-10 | R0 | P0 |
| EP-04 | Observability and evaluation | DP-08 | R1 | P1 |
| EP-05 | Autonomous tool execution | DP-16 | R1 | P1 |
| EP-06 | Retrieval quality | DP-17 | R2 | P1 |
| EP-07 | Agent configuration | *new, propose DP-18* | R1 | P1 |
| EP-08 | Email lifecycle | DP-09 | R3 | P2 |
| EP-09 | Embeddable widget | DP-11 | R3 | P2 |
| EP-10 | Async ingestion and PDF | DP-12 | R2 | P2 |
| EP-11 | Support operations depth | DP-13 | R3 | P2 |
| EP-12 | Privacy and metering | DP-14, DP-15 | R4 | P2 |
| EP-13 | Engineering quality | DP-06 | R1 (parallel) | P1 |

**Release definitions**

- **R0 - Safe and deployable (v0.9):** EP-01, EP-02, EP-03. No autonomy claims.
- **R1 - Autonomous agent (v1.0):** EP-04, EP-05, EP-07, EP-13. The
  differentiator ships here.
- **R2 - Answer quality and scale (v1.1):** EP-06, EP-10.
- **R3 - SaaS surface (v1.2):** EP-08, EP-09, EP-11.
- **R4 - Commercial (v2.0, optional):** EP-12.

---

## 4. User stories

Legend: **Size** S (<= 1 session), M (2-3), L (4+). **Priority** P0 blocks a
real deployment, P1 needed for a credible launch, P2 growth.

### EP-01 - Safety and abuse baseline (R0, P0)

| ID | Story | Done when | Size |
|---|---|---|---|
| SAF-01 | As a platform operator, I want staff chat sends rate-limited per user so one account cannot burn LLM quota. | 429 + `Retry-After` after N msgs/window; normal traffic unaffected; tested. | S |
| SAF-02 | As a platform operator, I want voice transcription rate-limited per user and org so audio minutes cannot be abused. | Per-user and per-org counters; 429 with retry hint; tested. | M |
| SAF-03 | As an API consumer, I want a machine-readable retry delay on 429. | `Retry-After` header on every limited route; envelope keeps `retry_after_seconds`. | S |
| SAF-04 | As an operator, I want defined behavior when Redis is down. | Auth fails open, paid AI calls fail closed; in-process fallback unit-tested; policy documented. | S |
| SAF-05 | As a security reviewer, I want production CORS restricted. | Explicit methods/headers when `APP_ENV=production`; wildcard rejected at boot. | S |
| SAF-06 | As a security reviewer, I want security headers on errors too. | Regression tests assert headers on 200 and 4xx/5xx. | S |
| SAF-07 | As an operator, I want the app to refuse insecure production config. | Boot fails on debug, insecure cookies, wildcard CORS, dev JWT fallback. | S |
| SAF-08 | As a maintainer, I want CI to enforce quality. | Actions green; format, typecheck, coverage floor, dependency audit, Postgres job. | M |

### EP-02 - Deployable production stack (R0, P0)

| ID | Story | Done when | Size |
|---|---|---|---|
| DEP-01 | As an operator, I want a production backend image. | Multi-stage, non-root, no reload/bind mounts, healthcheck, pinned deps. | M |
| DEP-02 | As an operator, I want the frontend served like production. | Nginx image, `/api` reverse proxy, TLS termination documented. | M |
| DEP-03 | As an operator, I want a prod compose profile with no exposed data stores. | DB/Redis internal only, no default creds, env-driven config. | M |
| DEP-04 | As an operator, I want migrations applied once before boot. | Migration job/entrypoint; readiness only after schema is current. | M |
| DEP-05 | As a security reviewer, I want secrets out of files. | Platform secret store or mounted secrets; validators for required keys. | M |
| DEP-06 | As an operator, I want a key rotation procedure. | JWT/encryption rotation documented and rehearsed on staging. | M |
| DEP-07 | As an operator, I want a runbook. | Deploy, rollback, backup, restore, smoke test exercised once. | M |

### EP-03 - Isolation proof and test depth (R0, P0)

| ID | Story | Done when | Size |
|---|---|---|---|
| TEN-01 | As a maintainer, I want DB tests on real PostgreSQL + pgvector. | CI service-container job runs the suite; vector search covered. | M |
| TEN-02 | As a security reviewer, I want proof that tenants cannot see each other. | Matrix hits every tenant route as org A and B; asserts 403/404 and empty payloads. | L |
| TEN-03 | As a security reviewer, I want prompt-injection resistance. | Regression cases for tool-gate bypass, cross-tenant args, SSRF; all fail closed. | M |

### EP-04 - Observability and evaluation (R1, P1)

| ID | Story | Done when | Size |
|---|---|---|---|
| OBS-01 | As an engineer, I want to trace one turn end to end. | `request_id` -> `agent_run_id` -> `tool_execution_id` correlated in logs; test asserts linkage. | M |
| OBS-02 | As an engineer, I want errors reported with context. | Backend and frontend error tracking wired; PII scrubbed. | S |
| OBS-03 | As an operator, I want core metrics. | Latency, 5xx, LLM tokens/latency, RAG hit rate, tool failure, queue depth exposed. | L |
| OBS-04 | As an operator, I want alerts. | Rules for 5xx rate, LLM failure rate, readiness; documented. | S |
| OBS-05 | As a maintainer, I want evals in CI. | Golden dataset runs deterministically; score recorded; threshold gates merge. | L |

### EP-05 - Autonomous tool execution (R1, P1)

The core differentiator. Do not start until EP-01/02/03 are done.

| ID | Story | Done when | Size |
|---|---|---|---|
| AUT-01 | As a support lead, I want to choose `suggest` / `approve` / `auto` per tool. | Field + migration; high-risk defaults to `approve`; API and UI expose it; tested. | M |
| AUT-02 | As a support lead, I want an org autonomy policy. | Allowed tools, per-conversation action budget, per-tool rate limit, enforced server-side. | M |
| AUT-03 | As an operator, I want a kill switch. | Org and global switch stops `auto` immediately without deploy; audited. | M |
| AUT-04 | As an engineer, I want deterministic execution. | Schema, ownership, idempotency reuse, timeout, bounded retries; ledger row before/after; tests. | L |
| AUT-05 | As a customer, I want the agent to do low-risk actions without waiting. | `auto` tools execute within budget; high-risk still pause for approval. | M |
| AUT-06 | As a customer, I want truthful completion claims. | Reply says "done" only when ledger is `succeeded`; partial failure surfaces a compensation note. | M |
| AUT-07 | As an agent, I want a usable approval queue. | Expiry job, assignee, reason, payload preview, audit trail; stale approvals close automatically. | M |
| AUT-08 | As a maintainer, I want tool-selection evals. | 30-50 scenarios for tool choice, args, false execution, refusal; thresholds enforced in CI. | L |
| AUT-09 | As a support lead, I want autonomy metrics. | Auto-execution rate, approval rate, actions per conversation, success and p95 latency on the console. | S |

### EP-06 - Retrieval quality (R2, P1)

| ID | Story | Done when | Size |
|---|---|---|---|
| RAG-01 | As a customer, I want answers from both keywords and meaning. | Hybrid keyword + vector search per tenant; measured against vector-only baseline. | L |
| RAG-02 | As a customer, I want the best passages ranked first. | Reranker applied; eval score improves. | M |
| RAG-03 | As a support lead, I want stale docs excluded. | Document version/freshness metadata; stale content flagged or skipped. | M |
| RAG-04 | As a customer, I want citations I can trust. | Every factual claim maps to an existing chunk; integrity test. | M |
| RAG-05 | As a customer, I want an honest "I don't know". | Insufficient-context path refuses and escalates; eval covers it. | S |
| RAG-06 | As a maintainer, I want RAG evals in CI. | Accuracy, citation precision, refusal correctness scored and gated. | L |

### EP-07 - Agent configuration (R1, P1) - proposed DP-18

| ID | Story | Done when | Size |
|---|---|---|---|
| AGT-01 | As a support lead, I want to configure my agent. | CRUD API for name, tone, model, temperature, enabled tools, escalation rules. | M |
| AGT-02 | As a support lead, I want a settings screen. | Form with validation, loading/error states, role-gated to admin. | M |
| AGT-03 | As a support lead, I want safe changes. | Draft/active versions, activate and rollback, audit entry per change. | M |
| AGT-04 | As an engineer, I want the workflow to honor config. | Prompt/model/tools read from active config; version recorded on `AgentRun`. | M |

### EP-08 - Email lifecycle (R3, P2)

| ID | Story | Done when | Size |
|---|---|---|---|
| EML-01 | As an engineer, I want a provider abstraction. | Console/SMTP dev driver plus one real provider; sends audited. | M |
| EML-02 | As a new user, I want to verify my email. | Single-use, expiring token; unverified users limited; tested. | M |
| EML-03 | As a user, I want to reset my password. | Single-use token, rate-limited, no account enumeration; tested. | M |
| EML-04 | As an admin, I want to invite teammates. | Invite without an account, role pre-assigned, accept flow; tested. | M |
| EML-05 | As a staff member, I want notifications. | New reply and assigned-escalation emails, preferences respected. | M |

### EP-09 - Embeddable widget (R3, P2)

| ID | Story | Done when | Size |
|---|---|---|---|
| WGT-01 | As a tenant, I want to embed chat on my site. | Script tag, domain allowlist enforced server-side, demo page. | L |
| WGT-02 | As a visitor, I want to chat without an account. | Anonymous session bootstrap scoped to tenant; upgrade path to identified user. | M |
| WGT-03 | As a security reviewer, I want the widget sandboxed. | CSP/iframe rules, origin validation, abuse limits. | M |
| WGT-04 | As a visitor on mobile, I want it usable. | Keyboard navigation, contrast, responsive layout. | M |

### EP-10 - Async ingestion and PDF (R2, P2)

| ID | Story | Done when | Size |
|---|---|---|---|
| ING-01 | As an engineer, I want a real worker. | Redis-backed queue, graceful shutdown, concurrency limit, health signal. | L |
| ING-02 | As a support lead, I want to upload PDFs. | Text extraction with size/type/magic-byte validation. | M |
| ING-03 | As a support lead, I want ingestion status. | `pending -> processing -> indexed/failed`, retries, visible errors. | M |
| ING-04 | As a support lead, I want re-indexing on update. | Checksum dedup; update triggers re-chunk/embed without duplicates. | S |

### EP-11 - Support operations depth (R3, P2)

| ID | Story | Done when | Size |
|---|---|---|---|
| OPS-01 | As a support lead, I want SLA timers. | Policy per priority; breach warnings in inbox; tested. | M |
| OPS-02 | As a support lead, I want automatic assignment. | Round-robin/load rules; deterministic and auditable. | M |
| OPS-03 | As an agent, I want canned replies. | Tenant-scoped macros with variables; insert in composer. | M |
| OPS-04 | As an agent, I want tags and search. | Tag CRUD, filter by tag, text search, saved views. | M |
| OPS-05 | As a customer, I want replies to stream. | SSE token stream with graceful fallback to the current request. | M |
| OPS-06 | As a support lead, I want CSAT drilldown. | Low-rating list linked to conversations and agent runs. | S |

### EP-12 - Privacy and metering (R4, P2)

| ID | Story | Done when | Size |
|---|---|---|---|
| PRV-01 | As a customer, I want my data exported. | Tenant-scoped export of conversations, messages, feedback. | M |
| PRV-02 | As a customer, I want my data deleted. | Deletion plus retention policy; cascades verified. | M |
| PRV-03 | As a security reviewer, I want PII out of logs. | Redaction rules; audit-log retention configured. | M |
| PRV-04 | As an operator, I want usage metering. | Per-tenant tokens, audio seconds, actions; quota counters. | L |
| PRV-05 | As a business owner, I want billing hooks. | Usage export/webhook; no payment provider integration required. | L |

### EP-13 - Engineering quality (R1, parallel, P1)

| ID | Story | Done when | Size |
|---|---|---|---|
| QLT-01 | As a maintainer, I want smaller services. | `conversation_service.py` split by responsibility; no file > 400 lines without a note. | M |
| QLT-02 | As a maintainer, I want a maintainable tools UI. | `ToolsPage.tsx` split into list, form, and execution history. | S |
| QLT-03 | As a maintainer, I want a maintainable voice hook. | `useVoiceConversation.ts` split into recognition, transport, state. | S |
| QLT-04 | As a maintainer, I want static types. | mypy/pyright in CI; `Any` leaks fixed in admin/approvals/executor. | M |
| QLT-05 | As a maintainer, I want one reply pipeline. | Staff and portal turn logic share one service path. | M |
| QLT-06 | As an operator, I want lower latency. | LangGraph compiled once at startup. | S |
| QLT-07 | As a reader, I want an honest repo. | Empty `features/*` placeholder folders removed or implemented. | S |

---

## 5. Next sprint: safety close-out (R0)

These are small, independent, and unblock everything else. Ship them before
touching autonomy.

| Order | Story | Why now |
|---|---|---|
| 1 | SAF-01 | Staff chat is the easiest quota drain |
| 2 | SAF-02 | Voice minutes are the most expensive abuse vector |
| 3 | SAF-03 | One header fix shared by all limited routes |
| 4 | SAF-04 | Proves the fallback is real, not aspirational |
| 5 | SAF-05, SAF-06, SAF-07 | Closes DP-03 and makes production config safe |
| 6 | SAF-08 | Makes every later story cheaper to verify |
| 7 | TEN-01 | Prevents SQLite-only regressions before autonomy |
| 8 | QLT-07, QLT-06 | Cheap cleanup, immediate clarity |

**Sprint exit criteria:** staff chat and voice return 429 with `Retry-After`
under burst load; Redis-down behavior is tested; production config rejects
insecure values; CI enforces format, types, coverage, and a Postgres job.

### Detailed acceptance criteria

**SAF-01 - Staff chat rate limit**

- [ ] Key is `chat:{org_id}:{user_id}` with a configurable window and limit.
- [ ] A burst above the limit returns 429 with the standard error envelope.
- [ ] `Retry-After` is present and matches the remaining window.
- [ ] A test sends N+1 messages and asserts N pass, 1 fails, then recovery
      after the window (time frozen or short window in test config).
- [ ] Normal conversation tests still pass.
- [ ] No schema change.

**SAF-02 - Voice rate limit**

- [ ] Separate counters for customer and staff transcription.
- [ ] Per-user limit plus per-org cap to bound cost.
- [ ] 429 returned before any provider call is made.
- [ ] Test asserts the provider is not called when limited.
- [ ] Limit values documented in `.env.example`.

**SAF-03 - Retry-After**

- [ ] The limiter returns reset seconds, not a boolean.
- [ ] Header set on 429 for auth, chat, portal writes, and voice.
- [ ] Body still includes `retry_after_seconds` for the frontend.
- [ ] A shared test covers every limited route.

**SAF-04 - Redis outage policy**

- [ ] In-process fallback is exercised with Redis unreachable.
- [ ] Auth allows login (fail open) and logs a warning.
- [ ] Paid AI routes fail closed with a clear 503/429 message.
- [ ] Policy documented in `docs/SECURITY.md` or the plan.
- [ ] Test does not leave global state mutated for other tests.

**SAF-05/06/07 - Production config and headers**

- [ ] Production CORS uses explicit methods and headers.
- [ ] Wildcard origin, debug, insecure cookies, and dev JWT fallback fail boot.
- [ ] Headers asserted on 200, 401, 404, and 500 responses.
- [ ] Tests cover both `APP_ENV=development` and `production`.

**SAF-08 - CI gates**

- [ ] `ruff format --check` and `ruff check` block merges.
- [ ] Frontend `tsc --noEmit` (or `npm run build`) blocks merges.
- [ ] Coverage reported with a 75% floor.
- [ ] `pip-audit` and `npm audit` run (non-blocking first, then blocking).
- [ ] Postgres + pgvector service job runs DB tests.
- [ ] `startup_failure` root cause documented.

---

## 6. Next major release: autonomous agent (R1)

Sequence, not a date:

1. **OBS-01/02** - make turns traceable before making them autonomous.
2. **AUT-01** - add `autonomy_mode`, migrate, default high-risk to `approve`.
3. **AUT-02/03** - org policy and kill switch; nothing autonomous without them.
4. **AUT-04** - harden the executor: idempotency reuse, retries, pre/post ledger.
5. **AUT-05/06** - enable `auto` for low-risk tools; enforce truthfulness of
   completion claims.
6. **AUT-07** - schedule `expire_stale` and finish the approval queue.
7. **AUT-08** - build the 30-50 scenario eval set; gate CI.
8. **AUT-09** - expose autonomy metrics on the operations console.
9. **EP-07** - agent configuration so tenants can control behavior.

**Release exit criteria**

- Low-risk actions complete without approval; high-risk still pause.
- Zero cross-tenant or unauthorized executions in the isolation matrix.
- Zero false completion claims in the eval set.
- Kill switch verified end to end.
- Eval thresholds enforced in CI.

---

## 7. Learning-by-doing track

Each story is a vertical slice. Build the test first, then the API, then the
UI, then explain the flow. Suggested order for skill growth:

| Story | React / TypeScript skill | FastAPI / Python skill | Proof of mastery |
|---|---|---|---|
| SAF-06 | - | middleware, pytest parametrization | Header test fails before fix |
| OPS-04 | forms, query params, optimistic cache | join table, migration, filtered pagination | Tag filter survives reload |
| AGT-02 | complex form + zod, dirty state | CRUD, RBAC, audit | Rollback restores active config |
| AUT-01 | policy editor, guarded controls | enum migration, policy engine | High-risk tool cannot be `auto` |
| AUT-04 | execution status timeline | transactions, idempotency, retries | Duplicate request yields one ledger row |
| AUT-07 | approval queue with countdown | scheduled job, TTL, concurrency | Stale approval auto-expires |
| OBS-03 | metrics panel | Prometheus instrumentation | One turn visible in metrics |
| RAG-01 | citation rendering | SQL hybrid search, pgvector | Hybrid beats baseline on eval |
| ING-01 | upload progress polling | Redis queue, worker lifecycle | Large PDF never blocks a request |
| WGT-01 | framework-free embed script | anonymous sessions, CORS/CSP | Cross-origin demo works, wrong origin blocked |

Rule: do not move to the next story until you can explain the previous one
without opening the file.

---

## 8. Decisions needed

1. **Add DP-18 (agent configuration) to the development plan?** The model exists
   but is unreachable, and autonomy without tenant controls is not shippable.
2. **Streaming (OPS-05) in v1.0 or v1.1?** It affects perceived latency and the
   workflow shape, so deciding late is expensive.
3. **Email provider for DP-09.** Must stay free-tier compatible (SMTP/console
   dev driver first).
4. **Eval thresholds.** Proposal: groundedness >= 95%, false execution = 0,
   tool selection >= 90%, refusal correctness >= 95%.

---

## 9. Immediate actions

1. Commit and push the operations-console work and this document.
2. Create GitHub issues for EP-01 stories (SAF-01 ... SAF-08) with `priority:P0`.
3. Implement the safety close-out sprint.
4. Fix `expire_stale` scheduling as part of AUT-07, but add a temporary worker
   hook as soon as the worker is real (ING-01).
5. Start AUT-01 only after CI and Postgres tests are green.
