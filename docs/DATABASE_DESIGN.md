# Database Design Document

**Project:** AegisSupport — Autonomous AI Customer Support SaaS  
**Database Engine:** PostgreSQL 16 + `pgvector` extension  
**ORM / Migrations:** SQLAlchemy 2.x (async `psycopg`/`asyncpg`) + Alembic

---

## 1. Design Principles

1. **Multi-Tenant Isolation:** Every tenant-owned table includes a non-null `organization_id` (`UUID` FK to `organizations.id`) and composite indexes leading with `organization_id`.
2. **Primary Keys:** UUIDv4/UUIDv7 (`UUID`) primary keys across all domain tables to prevent enumeration attacks.
3. **Referential Integrity:** Foreign keys with explicit `ON DELETE` behaviors (`CASCADE` for owned children like chunks/messages, `RESTRICT` or `SET NULL` for audit/historical references).
4. **Vector Storage:** `pgvector` column `vector(1536)` (configurable dimension aligned with the active `EmbeddingProvider` at deployment) with HNSW cosine index (`vector_cosine_ops`) and mandatory `WHERE organization_id = :org_id` filtering.
5. **LangGraph Persistence:** LangGraph uses `langgraph-checkpoint-postgres` tables (`checkpoints`, `checkpoint_blobs`, `checkpoint_writes`) in the same PostgreSQL database so conversation state and human-in-the-loop interrupts survive restarts.

---

## 2. Entity-Relationship Diagram (ERD)

```mermaid
erDiagram
    organizations ||--o{ org_memberships : "has"
    users ||--o{ org_memberships : "belongs to"
    users ||--o{ user_sessions : "owns"
    organizations ||--o| agent_configs : "configures"
    organizations ||--o{ customers : "serves"
    organizations ||--o{ documents : "owns"
    documents ||--o{ document_chunks : "splits into"
    organizations ||--o{ tools : "registers"
    organizations ||--o{ conversations : "hosts"
    customers ||--o{ conversations : "initiates"
    users ||--o{ conversations : "assigned to"
    conversations ||--o{ messages : "contains"
    conversations ||--o{ agent_runs : "executes"
    messages ||--o{ agent_runs : "triggers"
    agent_runs ||--o{ tool_executions : "invokes"
    tools ||--o{ tool_executions : "executed via"
    tool_executions ||--o| approval_requests : "gated by"
    users ||--o{ approval_requests : "reviews"
    conversations ||--o{ escalations : "escalates to"
    agent_runs ||--o{ escalations : "triggers"
    users ||--o{ escalations : "handles"
    conversations ||--o| conversation_feedback : "receives"
    organizations ||--o{ audit_logs : "records"
```

---

## 3. Schema Specification

### 3.1 Identity & Multi-Tenancy

#### `organizations`
| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | PK | Organization identifier |
| `name` | `VARCHAR(120)` | NOT NULL | Display name |
| `slug` | `VARCHAR(80)` | UNIQUE, NOT NULL | URL-safe tenant identifier for portal/widget |
| `status` | `VARCHAR(20)` | NOT NULL, DEFAULT `'active'` | `active`, `suspended` |
| `settings` | `JSONB` | NOT NULL, DEFAULT `'{}'` | Branding, retention, widget origin allowlist |
| `created_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` | |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` | |

#### `users`
| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | PK | Business user identifier |
| `email` | `VARCHAR(255)` | UNIQUE, NOT NULL | Normalized lowercase |
| `password_hash` | `TEXT` | NOT NULL | Argon2id hash |
| `full_name` | `VARCHAR(120)` | NOT NULL | |
| `is_active` | `BOOLEAN` | NOT NULL, DEFAULT `true` | |
| `is_superadmin` | `BOOLEAN` | NOT NULL, DEFAULT `false` | Platform operator flag |
| `created_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` | |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` | |

#### `org_memberships`
| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | PK | |
| `organization_id` | `UUID` | FK -> `organizations.id` ON DELETE CASCADE, NOT NULL | |
| `user_id` | `UUID` | FK -> `users.id` ON DELETE CASCADE, NOT NULL | |
| `role` | `VARCHAR(20)` | NOT NULL | `owner`, `admin`, `agent`, `viewer` |
| `invited_by` | `UUID` | FK -> `users.id` ON DELETE SET NULL, NULLABLE | |
| `created_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` | |
- **Unique Index:** `(organization_id, user_id)`

#### `user_sessions`
| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | PK | Session token record ID |
| `family_id` | `UUID` | NOT NULL, INDEXED | Token rotation family ID |
| `user_id` | `UUID` | FK -> `users.id` ON DELETE CASCADE, NOT NULL | |
| `refresh_token_hash` | `VARCHAR(128)` | UNIQUE, NOT NULL | SHA-256 of opaque refresh token |
| `user_agent` | `TEXT` | NULLABLE | |
| `ip_address` | `INET` | NULLABLE | |
| `expires_at` | `TIMESTAMPTZ` | NOT NULL | |
| `revoked_at` | `TIMESTAMPTZ` | NULLABLE | Set on logout or rotation/reuse breach |
| `created_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` | |

#### `customers`
| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | PK | |
| `organization_id` | `UUID` | FK -> `organizations.id` ON DELETE CASCADE, NOT NULL | |
| `external_id` | `VARCHAR(120)` | NULLABLE | Tenant's external customer ID |
| `email` | `VARCHAR(255)` | NULLABLE | |
| `name` | `VARCHAR(120)` | NOT NULL, DEFAULT `'Guest'` | |
| `metadata` | `JSONB` | NOT NULL, DEFAULT `'{}'` | Plan tier, locale, etc. |
| `created_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` | |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` | |
- **Partial Unique Indexes:** `(organization_id, external_id) WHERE external_id IS NOT NULL`, `(organization_id, email) WHERE email IS NOT NULL`

---

### 3.2 Agent Configuration & Knowledge Base

#### `agent_configs`
| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | PK | |
| `organization_id` | `UUID` | FK -> `organizations.id` ON DELETE CASCADE, UNIQUE, NOT NULL | One active config per org |
| `name` | `VARCHAR(100)` | NOT NULL, DEFAULT `'Support Assistant'` | |
| `system_prompt` | `TEXT` | NOT NULL | Tenant-specific instructions |
| `persona` | `VARCHAR(255)` | NOT NULL, DEFAULT `'Helpful, concise, accurate'` | Tone/persona summary |
| `llm_provider` | `VARCHAR(50)` | NOT NULL, DEFAULT `'groq'` | Provider key |
| `llm_model` | `VARCHAR(100)` | NOT NULL, DEFAULT `'llama-3.3-70b-versatile'` | Model identifier |
| `temperature` | `FLOAT` | NOT NULL, DEFAULT `0.2` | Range `0.0..1.0` |
| `max_tokens` | `INTEGER` | NOT NULL, DEFAULT `1024` | |
| `confidence_threshold` | `FLOAT` | NOT NULL, DEFAULT `0.65` | Below triggers verification retry / escalation |
| `auto_escalate_threshold` | `FLOAT` | NOT NULL, DEFAULT `0.40` | Direct escalation cutoff |
| `enabled_features` | `JSONB` | NOT NULL, DEFAULT `'{"rag": true, "tools": true, "auto_escalate": true}'` | |
| `is_active` | `BOOLEAN` | NOT NULL, DEFAULT `true` | |
| `created_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` | |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` | |

#### `documents`
| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | PK | |
| `organization_id` | `UUID` | FK -> `organizations.id` ON DELETE CASCADE, NOT NULL | |
| `title` | `VARCHAR(255)` | NOT NULL | |
| `source_type` | `VARCHAR(20)` | NOT NULL | `upload`, `url`, `manual` |
| `file_name` | `VARCHAR(255)` | NULLABLE | Sanitized original filename |
| `mime_type` | `VARCHAR(100)` | NULLABLE | |
| `file_size_bytes` | `BIGINT` | NULLABLE | |
| `storage_path` | `TEXT` | NULLABLE | Tenant-prefixed storage key |
| `checksum_sha256` | `VARCHAR(64)` | NULLABLE | Deduplication & integrity |
| `content` | `TEXT` | NULLABLE | Raw text retained so a document can be re-indexed |
| `status` | `VARCHAR(20)` | NOT NULL, DEFAULT `'pending'` | `pending`, `processing`, `indexed`, `failed` |
| `error_message` | `TEXT` | NULLABLE | Sanitized failure reason |
| `chunk_count` | `INTEGER` | NOT NULL, DEFAULT `0` | |
| `uploaded_by` | `UUID` | FK -> `users.id` ON DELETE SET NULL, NULLABLE | |
| `created_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` | |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` | |
- **Indexes:** `(organization_id, status)`, `(organization_id, created_at DESC)`

#### `document_chunks`
| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | PK | |
| `organization_id` | `UUID` | FK -> `organizations.id` ON DELETE CASCADE, NOT NULL | Denormalized for fast vector filter |
| `document_id` | `UUID` | FK -> `documents.id` ON DELETE CASCADE, NOT NULL | |
| `chunk_index` | `INTEGER` | NOT NULL | Sequential index within document |
| `content` | `TEXT` | NOT NULL | Sanitized chunk text |
| `token_count` | `INTEGER` | NOT NULL | |
| `embedding` | `vector(1536)` | NOT NULL | Embedding vector |
| `metadata` | `JSONB` | NOT NULL, DEFAULT `'{}'` | Heading, page number, section |
| `created_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` | |
- **Indexes:**
  - `(organization_id, document_id, chunk_index)` UNIQUE
  - HNSW index on `embedding` (`vector_cosine_ops`) + B-tree on `organization_id`
  - GIN index on `to_tsvector('english', content)` for hybrid keyword + vector search

---

### 3.3 Tools Registry & Conversations

#### `tools`
| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | PK | |
| `organization_id` | `UUID` | FK -> `organizations.id` ON DELETE CASCADE, NOT NULL | |
| `name` | `VARCHAR(100)` | NOT NULL | Human-readable tool name |
| `slug` | `VARCHAR(80)` | NOT NULL | Function identifier exposed to planner |
| `description` | `TEXT` | NOT NULL | Used by LLM tool selection |
| `tool_type` | `VARCHAR(20)` | NOT NULL | `webhook`, `http_api`, `builtin` |
| `endpoint_url` | `TEXT` | NULLABLE | Validated HTTPS URL |
| `http_method` | `VARCHAR(10)` | NULLABLE | `GET`, `POST`, `PUT`, `PATCH`, `DELETE` |
| `input_schema` | `JSONB` | NOT NULL | JSON Schema for strict argument validation |
| `output_schema` | `VARCHAR(500)` | NULLABLE | Optional expected response schema |
| `auth_config_encrypted` | `TEXT` | NULLABLE | Fernet/AES-GCM encrypted headers/bearer secret |
| `required_permission` | `VARCHAR(80)` | NOT NULL, DEFAULT `'tools:execute'` | Backend permission key |
| `risk_level` | `VARCHAR(10)` | NOT NULL, DEFAULT `'low'` | `low`, `medium`, `high` |
| `requires_approval` | `BOOLEAN` | NOT NULL, DEFAULT `false` | Forces human approval before execution |
| `is_enabled` | `BOOLEAN` | NOT NULL, DEFAULT `true` | |
| `timeout_ms` | `INTEGER` | NOT NULL, DEFAULT `5000` | Bounded `500..30000` |
| `created_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` | |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` | |
- **Unique Index:** `(organization_id, slug)`

#### `conversations`
| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | PK | |
| `organization_id` | `UUID` | FK -> `organizations.id` ON DELETE CASCADE, NOT NULL | |
| `customer_id` | `UUID` | FK -> `customers.id` ON DELETE CASCADE, NOT NULL | |
| `assigned_user_id` | `UUID` | FK -> `users.id` ON DELETE SET NULL, NULLABLE | Human agent when assigned |
| `subject` | `VARCHAR(255)` | NULLABLE | |
| `channel` | `VARCHAR(20)` | NOT NULL, DEFAULT `'portal'` | `widget`, `portal`, `api` |
| `status` | `VARCHAR(25)` | NOT NULL, DEFAULT `'open'` | `open`, `ai_handling`, `waiting_approval`, `escalated`, `resolved`, `closed` |
| `priority` | `VARCHAR(15)` | NOT NULL, DEFAULT `'normal'` | `low`, `normal`, `high`, `urgent` |
| `detected_intent` | `VARCHAR(100)` | NULLABLE | Latest detected customer intent |
| `summary` | `TEXT` | NULLABLE | Rolling AI/handoff summary |
| `resolved_at` | `TIMESTAMPTZ` | NULLABLE | |
| `created_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` | |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` | |
- **Indexes:** `(organization_id, status, updated_at DESC)`, `(organization_id, customer_id, created_at DESC)`

#### `messages`
| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | PK | |
| `organization_id` | `UUID` | FK -> `organizations.id` ON DELETE CASCADE, NOT NULL | |
| `conversation_id` | `UUID` | FK -> `conversations.id` ON DELETE CASCADE, NOT NULL | |
| `sender_type` | `VARCHAR(20)` | NOT NULL | `customer`, `ai`, `human_agent`, `system` |
| `sender_id` | `UUID` | NULLABLE | `customer_id` or `user_id` |
| `content` | `TEXT` | NOT NULL | |
| `content_type` | `VARCHAR(25)` | NOT NULL, DEFAULT `'text'` | `text`, `markdown`, `tool_event`, `approval_request` |
| `citations` | `JSONB` | NULLABLE | Array of `{document_id, title, chunk_id, score}` |
| `metadata` | `JSONB` | NOT NULL, DEFAULT `'{}'` | |
| `created_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` | |
- **Indexes:** `(organization_id, conversation_id, created_at ASC)`

---

### 3.4 Agent Runs, Tool Executions, Approvals, Escalations, Feedback & Audit

#### `agent_runs`
| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | PK | |
| `organization_id` | `UUID` | FK -> `organizations.id` ON DELETE CASCADE, NOT NULL | |
| `conversation_id` | `UUID` | FK -> `conversations.id` ON DELETE CASCADE, NOT NULL | |
| `trigger_message_id` | `UUID` | FK -> `messages.id` ON DELETE CASCADE, NOT NULL | |
| `thread_id` | `VARCHAR(160)` | NOT NULL | `org:{org_id}:conv:{conv_id}` |
| `status` | `VARCHAR(25)` | NOT NULL | `running`, `waiting_approval`, `completed`, `escalated`, `failed` |
| `intent` | `VARCHAR(100)` | NULLABLE | |
| `goal` | `TEXT` | NULLABLE | |
| `plan` | `JSONB` | NULLABLE | Ordered task list |
| `verification_result` | `JSONB` | NULLABLE | Groundedness/policy check output |
| `confidence_score` | `FLOAT` | NULLABLE | `0.0..1.0` |
| `token_usage` | `JSONB` | NOT NULL, DEFAULT `'{}'` | Prompt, completion, total tokens |
| `latency_ms` | `INTEGER` | NULLABLE | End-to-end execution duration |
| `error_message` | `TEXT` | NULLABLE | |
| `started_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` | |
| `completed_at` | `TIMESTAMPTZ` | NULLABLE | |

#### `tool_executions`
| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | PK | |
| `organization_id` | `UUID` | FK -> `organizations.id` ON DELETE CASCADE, NOT NULL | |
| `agent_run_id` | `UUID` | NULLABLE | Links the invocation to a LangGraph run when available |
| `conversation_id` | `UUID` | FK -> `conversations.id` ON DELETE CASCADE, NULLABLE | Nullable for admin tester calls |
| `tool_id` | `UUID` | FK -> `tools.id` ON DELETE RESTRICT, NOT NULL | |
| `idempotency_key` | `VARCHAR(128)` | NOT NULL | Prevents duplicate external mutations |
| `input_payload` | `JSONB` | NOT NULL | Validated tool arguments |
| `output_payload` | `JSONB` | NULLABLE | Sanitized tool result |
| `status` | `VARCHAR(25)` | NOT NULL | `pending_approval`, `approved`, `rejected`, `running`, `succeeded`, `failed` |
| `error_message` | `TEXT` | NULLABLE | |
| `executed_by_type` | `VARCHAR(20)` | NOT NULL | `ai`, `human_approved` |
| `duration_ms` | `INTEGER` | NULLABLE | |
| `created_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` | |
| `completed_at` | `TIMESTAMPTZ` | NULLABLE | |
- **Unique Index:** `(organization_id, idempotency_key)`

#### `approval_requests`
| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | PK | |
| `organization_id` | `UUID` | FK -> `organizations.id` ON DELETE CASCADE, NOT NULL | |
| `conversation_id` | `UUID` | FK -> `conversations.id` ON DELETE CASCADE, NULLABLE | Nullable for admin tester runs |
| `agent_run_id` | `UUID` | FK -> `agent_runs.id` ON DELETE CASCADE, NULLABLE | |
| `tool_execution_id` | `UUID` | FK -> `tool_executions.id` ON DELETE CASCADE, UNIQUE, NULLABLE | Set for tool approvals; executed once approved |
| `requested_action` | `VARCHAR(160)` | NOT NULL | Summary of tool + action |
| `reason` | `TEXT` | NOT NULL | Why agent proposed this action |
| `risk_level` | `VARCHAR(10)` | NOT NULL | `low`, `medium`, `high` |
| `payload_preview` | `JSONB` | NOT NULL | Redacted preview shown to human reviewer |
| `status` | `VARCHAR(20)` | NOT NULL, DEFAULT `'pending'` | `pending`, `approved`, `rejected`, `expired` |
| `reviewed_by` | `UUID` | FK -> `users.id` ON DELETE SET NULL, NULLABLE | |
| `review_note` | `TEXT` | NULLABLE | |
| `expires_at` | `TIMESTAMPTZ` | NOT NULL | TTL (default 24h) |
| `reviewed_at` | `TIMESTAMPTZ` | NULLABLE | |
| `created_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` | |
- **Indexes:** `(organization_id, status, created_at DESC)`

#### `escalations`
| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | PK | |
| `organization_id` | `UUID` | FK -> `organizations.id` ON DELETE CASCADE, NOT NULL | |
| `conversation_id` | `UUID` | FK -> `conversations.id` ON DELETE CASCADE, NOT NULL | |
| `agent_run_id` | `UUID` | FK -> `agent_runs.id` ON DELETE SET NULL, NULLABLE | |
| `reason` | `VARCHAR(40)` | NOT NULL | `low_confidence`, `customer_requested`, `policy_violation`, `tool_failure`, `approval_rejected`, `max_retries` |
| `reason_detail` | `TEXT` | NOT NULL | |
| `status` | `VARCHAR(20)` | NOT NULL, DEFAULT `'open'` | `open`, `assigned`, `in_progress`, `resolved` |
| `assigned_to` | `UUID` | FK -> `users.id` ON DELETE SET NULL, NULLABLE | |
| `resolved_by` | `UUID` | FK -> `users.id` ON DELETE SET NULL, NULLABLE | |
| `resolution_notes` | `TEXT` | NULLABLE | |
| `created_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` | |
| `resolved_at` | `TIMESTAMPTZ` | NULLABLE | |

#### `conversation_feedback`
| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | PK | |
| `organization_id` | `UUID` | FK -> `organizations.id` ON DELETE CASCADE, NOT NULL | |
| `conversation_id` | `UUID` | FK -> `conversations.id` ON DELETE CASCADE, UNIQUE, NOT NULL | One feedback per conversation |
| `customer_id` | `UUID` | FK -> `customers.id` ON DELETE CASCADE, NOT NULL | |
| `rating` | `SMALLINT` | NOT NULL, CHECK `rating BETWEEN 1 AND 5` | |
| `resolved_issue` | `BOOLEAN` | NOT NULL | |
| `comment` | `TEXT` | NULLABLE | |
| `created_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` | |

#### `audit_logs`
| Column | Type | Constraints | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | PK | |
| `organization_id` | `UUID` | FK -> `organizations.id` ON DELETE CASCADE, NOT NULL | |
| `actor_type` | `VARCHAR(20)` | NOT NULL | `user`, `customer`, `system`, `agent` |
| `actor_id` | `UUID` | NULLABLE | |
| `action` | `VARCHAR(100)` | NOT NULL | e.g., `tool.approved`, `document.deleted`, `member.role_updated` |
| `resource_type` | `VARCHAR(50)` | NOT NULL | |
| `resource_id` | `UUID` | NULLABLE | |
| `details` | `JSONB` | NOT NULL, DEFAULT `'{}'` | Redacted metadata (no secrets/PII dumps) |
| `ip_address` | `INET` | NULLABLE | |
| `created_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT `now()` | Append-only |
- **Indexes:** `(organization_id, created_at DESC)`, `(organization_id, action)`

---

## 4. Conversation & Approval State Transitions

```mermaid
stateDiagram-v2
    [*] --> open
    open --> ai_handling : Customer sends message
    ai_handling --> ai_handling : Autonomous RAG / low-risk tool
    ai_handling --> waiting_approval : Sensitive tool requires approval
    waiting_approval --> ai_handling : Human approves -> Graph resumes
    waiting_approval --> escalated : Human rejects or expires
    ai_handling --> escalated : Low confidence / max retries / customer request
    ai_handling --> resolved : Issue resolved
    escalated --> resolved : Human agent resolves escalation
    resolved --> closed : Auto-close / archived
    resolved --> open : Customer replies again
```
