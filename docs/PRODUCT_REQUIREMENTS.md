# Product Requirements Document (PRD)

**Project:** AegisSupport — Autonomous AI Customer Support SaaS  
**Phase:** Phase 0 (Architecture & Documentation)  
**Status:** Draft for Approval

---

## 1. Executive Summary

AegisSupport is a multi-tenant, production-grade autonomous AI customer support SaaS platform. It enables businesses (tenants) to deploy grounded, tool-capable AI support agents backed by company documentation and external business integrations, while enforcing strict organization-level data isolation, deterministic backend authorization, human-in-the-loop approvals for sensitive operations, and seamless human escalation.

---

## 2. Target Personas & Roles

### 2.1 Business Tenant Users (`users` via `org_memberships`)
| Role | Description | Core Capabilities |
| :--- | :--- | :--- |
| **Owner** (`owner`) | Organization creator / primary stakeholder | Full organization control, member role management, agent configuration, tool integration, approvals, escalations, analytics, audit logs |
| **Admin** (`admin`) | Operations or support engineering lead | Manage members (excluding owner transfer), upload/manage KB documents, configure AI agent, register/configure tools, review approvals & escalations, view analytics |
| **Human Agent** (`agent`) | Frontline support specialist | View assigned and queue conversations, reply to customers, review/approve/reject sensitive tool requests, handle and resolve escalations, view KB |
| **Viewer** (`viewer`) | Read-only stakeholder / auditor | Read-only access to conversations, agent activity, analytics, and audit logs |

### 2.2 End Customers (`customers`)
| Actor | Description | Core Capabilities |
| :--- | :--- | :--- |
| **Customer** (`customer`) | End-user seeking support from a tenant business | Start conversations, chat with AI agent, receive knowledge-grounded answers with citations, get troubleshooting help, request human support, view conversation history, submit post-resolution feedback |

---

## 3. Product Scope & Functional Requirements

### 3.1 Business (Tenant) Capabilities
1. **Organization & Tenant Management**
   - Register an account and create/manage one or more organizations (`organizations`).
   - Invite and manage organization members with RBAC roles (`owner`, `admin`, `agent`, `viewer`).
   - Isolate all tenant data strictly by `organization_id`.
2. **AI Support Agent Configuration**
   - Configure agent name, persona, system prompt, LLM provider/model (defaulting to Groq via provider-independent abstraction), temperature, max tokens, confidence thresholds, and auto-escalation rules (`agent_configs`).
   - Enable/disable autonomous capabilities (RAG retrieval, tool calling, auto-escalation).
3. **Knowledge Base & Document Management**
   - Upload company documentation (`PDF`, `Markdown`, `TXT`, or structured URL/manual entries) via `documents`.
   - Asynchronously parse, sanitize, chunk, embed, and index documents into `pgvector` (`document_chunks`).
   - Track indexing status (`pending`, `processing`, `indexed`, `failed`), reindex, or delete documents.
4. **External Business Tool Integrations**
   - Register external HTTP/webhook tools or built-in integrations (`tools`) with strict JSON input/output schemas, encrypted credentials, timeout limits, `risk_level` (`low`, `medium`, `high`), and `requires_approval` flags.
   - Test tool connectivity and inspect execution telemetry.
5. **Conversation Management & Agent Monitoring**
   - Browse and filter customer conversations by status (`open`, `ai_handling`, `waiting_approval`, `escalated`, `resolved`, `closed`), priority, and assigned agent.
   - Inspect real-time agent execution traces (`agent_runs`), detected intent, task plan, retrieved citations, verification score, and tool executions (`tool_executions`).
   - Take over conversations and send human agent replies.
6. **Human Approvals & Escalations**
   - Review pending sensitive tool actions (`approval_requests`) with full payload previews and approve or reject execution.
   - Manage customer and AI-triggered escalations (`escalations`), assign to support staff, record resolution notes, and close issues.
7. **Support Performance Analytics & Auditability**
   - Measure total conversations, AI resolution rate, escalation rate, average response latency, approval turnaround time, and CSAT feedback (`conversation_feedback`).
   - Review immutable tenant-scoped `audit_logs`.

### 3.2 Customer Capabilities
1. **Conversational AI Support**
   - Authenticate or establish a tenant-scoped customer portal/widget session.
   - Initiate support threads and exchange messages with the autonomous AI agent.
2. **Knowledge-Grounded Answers & Troubleshooting**
   - Receive answers grounded in the business's indexed knowledge base, complete with source citations.
   - Receive multi-step guided troubleshooting powered by stateful LangGraph workflows and authorized business tools (e.g., order lookup, account status check).
3. **Human Support Escalation**
   - Explicitly request a human agent at any point in a conversation (`POST .../escalate`).
   - Automatically be handed off when AI confidence falls below threshold, max retries are exceeded, or a sensitive request is rejected/blocked.
4. **Conversation History & Feedback**
   - View past and active conversations and full message transcripts.
   - Submit structured feedback (1–5 star rating, issue-resolved flag, and written comment).

---

## 4. Non-Functional Requirements

| Category | Requirement |
| :--- | :--- |
| **Tenant Isolation** | Zero cross-tenant data leakage across PostgreSQL tables, pgvector similarity queries, Redis keys, object storage, and LangGraph checkpoints. |
| **Authorization** | Backend RBAC and deterministic tool permission enforcement; LLM outputs are untrusted proposals and can never bypass authorization checks. |
| **Reliability** | Stateful agent checkpointing via PostgreSQL; bounded agent loops and retries; graceful degradation when LLM or external tools fail. |
| **Performance** | Standard CRUD API p95 < 200 ms; RAG vector search < 150 ms; asynchronous background document ingestion so uploads never block API workers. |
| **Observability** | Structured JSON logging with correlation/request IDs, `agent_runs` telemetry (tokens, latency, confidence), and immutable `audit_logs`. |
| **Maintainability** | Strict frontend/backend separation, typed Pydantic/TypeScript contracts, modular monolith Python backend (no microservices, no Node.js backend). |

---

## 5. High-Level Product User Journeys

```mermaid
flowchart LR
    subgraph Business["Business Admin & Support Team"]
        B1["Register & Create Org"] --> B2["Upload KB Docs"]
        B2 --> B3["Configure Agent & Tools"]
        B3 --> B4["Monitor Agent Runs"]
        B4 --> B5["Approve Sensitive Actions / Handle Escalations"]
        B5 --> B6["Review Analytics & CSAT"]
    end

    subgraph Customer["End Customer"]
        C1["Open Portal / Widget"] --> C2["Ask Support Question"]
        C2 --> C3{"AI Resolves?"}
        C3 -- "Yes (RAG / Low-Risk Tool)" --> C4["Receive Grounded Answer"]
        C3 -- "Needs Approval" --> B5
        C3 -- "No / Human Requested" --> C5["Escalated to Human Agent"]
        C4 --> C6["Submit Feedback"]
        C5 --> C6
    end
```

---

## 6. Acceptance Criteria (Phase 0 & Overall Product)

### Phase 0 Acceptance Criteria
- [ ] All seven architecture and design documents exist under `docs/` and contain complete Mermaid diagrams, schemas, agent flows, API contracts, security controls, and roadmap phases.
- [ ] Terminology, table names, status enums, role names, API routes, and phase boundaries are consistent across all seven documents.
- [ ] No application source code is written before Phase 0 sign-off.

### Platform Release Acceptance Criteria (Target End-State)
- [ ] Multi-tenant registration, login, session refresh/revocation, and RBAC enforcement pass automated integration tests.
- [ ] Cross-tenant access attempts (across REST, RAG retrieval, and tool execution) return `403`/`404` and are covered by isolation tests.
- [ ] Document upload triggers background chunking/embedding into `pgvector`, and agent responses cite tenant-specific chunks.
- [ ] LangGraph agent executes intent detection, planning, RAG, tool selection, backend permission validation, verification, and escalation with persisted state.
- [ ] High-risk / `requires_approval` tools pause via LangGraph interrupt, create an `approval_requests` row, and resume or abort deterministically upon human decision.
- [ ] Frontend provides clean, responsive workflows for both the Business Admin Console and Customer Support Portal with typed API clients and loading/error states.
