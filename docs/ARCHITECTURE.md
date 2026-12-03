# System Architecture Document

**Project:** AegisSupport — Autonomous AI Customer Support SaaS  
**Phase:** Phase 0 (Architecture & Documentation)

---

## 1. Architectural Philosophy

AegisSupport is designed as a **modular monolith** backed by **Python / FastAPI** and **PostgreSQL + pgvector**, paired with a **React + TypeScript SPA** frontend.

Key architectural principles:
1. **Strict Frontend/Backend Separation:** React/Vite serves purely as the presentation client communicating over typed JSON REST APIs (`/api/v1`). Node.js is used only for the frontend build/test toolchain and never as a backend runtime.
2. **Modular Monolith over Microservices:** Domain modules (`auth`, `organizations`, `conversations`, `knowledge_base`, `ai`, `tools`, `approvals`, `escalations`, `analytics`) live in clean service/repository boundaries within one deployable FastAPI codebase, avoiding distributed-system overhead.
3. **Thin Routes, Rich Services, Clean Repositories:** API routes handle HTTP parsing, auth dependencies, and Pydantic serialization. Business rules live in `services/`. Database queries live in `repositories/`.
4. **Decoupled AI Orchestration:** LangGraph orchestrates reasoning, state transitions, and tool invocation proposals, while deterministic Python services enforce tenant isolation, RBAC, tool permissions, and persistence.
5. **Provider-Independent AI Abstractions:** Both LLM inference (initially Groq) and embedding generation sit behind abstract Python interfaces (`LLMProvider`, `EmbeddingProvider`) so providers can be swapped via configuration without altering domain or graph logic.

---

## 2. High-Level System Architecture

```mermaid
flowchart TB
    subgraph Clients["Client Layer (Browser)"]
        AdminUI["Business Admin Console<br/>React + TypeScript + Vite"]
        CustomerUI["Customer Support Portal / Widget<br/>React + TypeScript + Vite"]
    end

    subgraph Edge["API Boundary"]
        FastAPI["FastAPI Application (/api/v1)<br/>Auth Middleware • Tenant Guard • Rate Limiter"]
    end

    subgraph CoreServices["Domain Services Layer"]
        AuthSvc["Auth & Session Service"]
        OrgSvc["Organization & RBAC Service"]
        ConvSvc["Conversation & Message Service"]
        KBSvc["Knowledge Base Service"]
        ToolSvc["Tool Registry & Executor Service"]
        ApprovalSvc["Approval & Escalation Service"]
        AnalyticsSvc["Analytics & Audit Service"]
    end

    subgraph AILayer["AI Orchestration Layer"]
        LG["LangGraph Stateful Runtime<br/>(Agent Graph + Interrupts)"]
        LLM["LLMProvider Abstraction<br/>(Default: Groq)"]
        Embed["EmbeddingProvider Abstraction"]
        RAG["RAG Retrieval Pipeline"]
    end

    subgraph AsyncLayer["Background Processing"]
        Redis["Redis<br/>(Queue Broker • Cache • Rate Limit)"]
        Worker["Python Background Worker<br/>(Doc Ingestion • Async Tools • Timeouts)"]
    end

    subgraph DataLayer["Persistence Layer"]
        PG["PostgreSQL 16 + pgvector<br/>(Tenant Data • Vectors • LangGraph Checkpoints)"]
        ObjStore["Document Storage<br/>(Local Volume / S3-compatible)"]
    end

    subgraph External["External Systems"]
        GroqAPI["Groq LLM API"]
        EmbedAPI["Embedding API / Local Model"]
        ExtTools["Tenant External Business APIs / Webhooks"]
    end

    AdminUI --> FastAPI
    CustomerUI --> FastAPI

    FastAPI --> AuthSvc
    FastAPI --> OrgSvc
    FastAPI --> ConvSvc
    FastAPI --> KBSvc
    FastAPI --> ToolSvc
    FastAPI --> ApprovalSvc
    FastAPI --> AnalyticsSvc

    ConvSvc --> LG
    ApprovalSvc --> LG
    LG --> LLM
    LG --> RAG
    LG --> ToolSvc

    KBSvc --> Redis
    ToolSvc --> Redis
    Redis --> Worker
    Worker --> KBSvc
    Worker --> Embed

    LLM --> GroqAPI
    Embed --> EmbedAPI
    ToolSvc --> ExtTools

    CoreServices --> PG
    RAG --> PG
    LG --> PG
    KBSvc --> ObjStore
```

---

## 3. Backend Module Architecture

```text
backend/
  app/
    main.py                 # FastAPI app factory, lifespan, middleware, exception handlers
    core/                   # Settings, security (JWT/Argon2/encryption), logging, dependencies
    db/                     # SQLAlchemy 2.x async engine, session factory, Base, pgvector setup
    models/                 # SQLAlchemy ORM models (strictly mapped to DATABASE_DESIGN.md)
    schemas/                # Pydantic v2 request/response DTOs & typed contracts
    repositories/           # Tenant-scoped SQLAlchemy data access classes
    services/               # Pure business logic & transaction orchestration
    integrations/           # External HTTP client wrappers, storage adapter, LLM/Embedding clients
    ai/
      agents/               # Agent runner service bridging ConvSvc <-> LangGraph
      graph/                # LangGraph StateGraph definition, nodes, edges, checkpointer
      tools/                # Tool adapter translating DB tool configs to callable specs + executor
      prompts/              # Versioned prompt templates & system prompt builders
      schemas/              # Pydantic structured output schemas (Intent, Plan, Verification)
      retrieval/            # Hybrid/vector retriever & citation formatter
    workers/                # Redis-backed background worker tasks (ingestion, expiration, retries)
    api/
      v1/                   # Thin FastAPI routers (auth, orgs, portal, conversations, kb, tools, approvals, escalations, analytics)
  alembic/                  # Database migrations
  tests/                    # Unit, repository isolation, API integration, and agent graph tests
  requirements.txt
```

### Layering Rules
- `api/v1/` **never** imports `models/` or executes SQL directly; it calls `services/` and returns `schemas/`.
- `services/` orchestrates `repositories/`, emits `audit_logs`, and enforces RBAC and tenant ownership.
- `ai/` **never** imports SQLAlchemy `Session` or `repositories/` directly; it receives tenant-scoped interfaces/callbacks (e.g., `RetrieverPort`, `ToolExecutionPort`) injected by `services/`.
- `repositories/` requires `organization_id` on every tenant-scoped query method to make accidental cross-tenant queries structurally difficult.

---

## 4. Frontend Module Architecture

```text
frontend/
  src/
    app/                    # App shell, router configuration, QueryClient & Auth providers
    components/
      ui/                   # Reusable accessible primitives (Button, Input, Modal, Badge, Table, Toast)
      layout/               # AdminSidebar, Topbar, PortalLayout, ProtectedRoute, ErrorBoundary
    features/
      auth/                 # Login, Register, Session management, Auth forms (RHF + Zod)
      organizations/        # Org switcher, org settings, member invitations & RBAC management
      conversations/        # Admin conversation inbox, customer chat portal, message stream, feedback
      knowledge-base/       # Document uploader, indexing status table, KB search tester
      agent-management/     # Agent prompt/model config, run trace inspector, confidence thresholds
      escalations/          # Escalation queue, assignment, resolution workflow, approval review queue
      analytics/            # Support KPIs, charts, CSAT breakdown, audit log viewer
    hooks/                  # Shared hooks (useAuth, useOrganization, useDebounce, usePolling)
    lib/                    # Axios/Fetch API client with token refresh interceptor, Zod helpers, formatters
    services/               # Typed API endpoint modules matching backend schemas
    types/                  # Shared TypeScript interfaces/types aligned with API_DESIGN.md
    styles/                 # Tailwind CSS entry & design tokens
```

---

## 5. Infrastructure & Data Flow

### 5.1 Request & Agent Turn Flow
1. Customer sends a message via `POST /api/v1/portal/{org_slug}/conversations/{id}/messages`.
2. FastAPI validates customer session & `organization_id`, persists the customer message via `ConversationService`.
3. `AgentRunnerService` loads `AgentConfig` for `organization_id`, creates an `AgentRun` record, and invokes LangGraph with `thread_id = "org:{org_id}:conv:{conv_id}"`.
4. LangGraph executes nodes (intent detection -> planning -> RAG retrieval -> tool selection -> backend permission validation -> execution/interrupt -> synthesis -> verification).
5. If a tool requires human approval, LangGraph suspends at `interrupt()`, persists checkpoint to PostgreSQL, creates `approval_requests`, sets conversation status to `waiting_approval`, and informs the customer/admin.
6. Upon admin/agent approval (`POST .../approvals/{id}/decision`), `ApprovalService` validates RBAC, updates the record, and resumes the LangGraph thread from its PostgreSQL checkpoint.

### 5.2 Background Document Ingestion Flow
1. Admin uploads a document (`POST /api/v1/organizations/{org_id}/documents`).
2. `KnowledgeBaseService` validates MIME type, size, and magic bytes, saves the raw file to isolated tenant storage, inserts `documents` row (`status = pending`), and enqueues a job in Redis.
3. Python background worker dequeues the job, extracts and sanitizes text, splits into overlapping token-bounded chunks, calls `EmbeddingProvider.embed_batch()`, and inserts `document_chunks` with `organization_id` into PostgreSQL (`pgvector`).
4. Document status transitions to `indexed` (or `failed` with sanitized error message).

---

## 6. Key Architecture Decision Records (ADRs)

| ADR | Decision | Rationale |
| :--- | :--- | :--- |
| **ADR-001** | Modular Monolith in FastAPI | Minimizes operational complexity, ensures transactional consistency across conversations, approvals, and checkpoints, and avoids microservice latency/overhead. |
| **ADR-002** | PostgreSQL + `pgvector` for relational, vector, and LangGraph checkpoint storage | Single ACID database simplifies tenant isolation, transactional outbox/audit writes, vector filtering by `organization_id`, and durable graph interrupts. |
| **ADR-003** | Provider-Independent LLM & Embedding Interfaces | Isolates Groq SDK specifics inside `integrations/` so model or vendor changes require zero changes to LangGraph nodes or services. |
| **ADR-004** | Deterministic Backend Tool Gate | LLM tool-calling produces *proposals* only; Python `ToolPermissionService` and `ApprovalService` enforce schemas, scopes, SSRF rules, and human approval gates. |
| **ADR-005** | Redis + Python Worker for Async Work | Keeps FastAPI event loop responsive during heavy PDF parsing, embedding generation, and external webhook retries without introducing Node.js or external orchestration servers. |
