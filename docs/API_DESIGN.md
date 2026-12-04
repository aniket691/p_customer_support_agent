# API Design Document

**Project:** AegisSupport — Autonomous AI Customer Support SaaS  
**Base URL:** `/api/v1`  
**Protocol:** HTTP/JSON (FastAPI + Pydantic v2)

---

## 1. API Conventions

### 1.1 Standard Error Envelope
All `4xx`/`5xx` errors return a consistent JSON structure:
```json
{
  "error": {
    "code": "RESOURCE_NOT_FOUND",
    "message": "Conversation not found.",
    "details": null,
    "request_id": "req_01J..."
  }
}
```

### 1.2 Standard Pagination Envelope
List endpoints accept `?limit=20&offset=0` (max `limit = 100`) and return:
```json
{
  "items": [],
  "total": 42,
  "limit": 20,
  "offset": 0
}
```

### 1.3 Authentication Schemes
- **Business Admin API (`/auth/*`, `/organizations/*`):** `Authorization: Bearer <access_jwt>` + `HttpOnly` refresh cookie (`aegis_refresh_token`) on `/auth/refresh` and `/auth/logout`.
- **Customer Portal API (`/portal/{org_slug}/*`):** `Authorization: Bearer <customer_jwt>` issued by `POST /portal/{org_slug}/sessions`.

---

## 2. Health & Auth Endpoints

| Method | Path | Auth | Request Body | Response (`200`/`201`) |
| :--- | :--- | :--- | :--- | :--- |
| `GET` | `/health` | Public | - | `{"status": "ok"}` |
| `GET` | `/health/ready` | Public | - | `{"status": "ready", "db": "up", "redis": "up"}` |
| `POST` | `/auth/register` | Public | `{"email", "password", "full_name", "organization_name"}` | `201`: `{"user", "organization", "access_token"}` (+ refresh cookie) |
| `POST` | `/auth/login` | Public | `{"email", "password"}` | `200`: `{"user", "organizations": [], "access_token"}` (+ refresh cookie) |
| `POST` | `/auth/refresh` | Cookie | - | `200`: `{"access_token", "expires_in"}` (rotates refresh cookie) |
| `POST` | `/auth/logout` | Bearer / Cookie | - | `204 No Content` (revokes session) |
| `GET` | `/auth/me` | Bearer | - | `200`: `{"id", "email", "full_name", "memberships": []}` |

---

## 3. Organizations & Members Endpoints

All endpoints under `/organizations/{org_id}` require authenticated membership in `org_id`.

| Method | Path | Min Role | Request Body / Query | Response |
| :--- | :--- | :--- | :--- | :--- |
| `POST` | `/organizations` | User | `{"name", "slug"?}` | `201`: `OrganizationOut` |
| `GET` | `/organizations` | User | - | `200`: `list[OrganizationWithRoleOut]` |
| `GET` | `/organizations/{org_id}` | `viewer` | - | `200`: `OrganizationOut` |
| `PATCH` | `/organizations/{org_id}` | `owner` | `{"name"?, "settings"?}` | `200`: `OrganizationOut` |
| `GET` | `/organizations/{org_id}/members` | `viewer` | - | `200`: `list[MemberOut]` |
| `POST` | `/organizations/{org_id}/members` | `admin` | `{"email", "role"}` | `201`: `MemberOut` |
| `PATCH` | `/organizations/{org_id}/members/{member_id}` | `admin` | `{"role"}` | `200`: `MemberOut` |
| `DELETE` | `/organizations/{org_id}/members/{member_id}` | `admin` | - | `204 No Content` |

---

## 4. Agent Configuration & Monitoring Endpoints

| Method | Path | Min Role | Request Body / Query | Response |
| :--- | :--- | :--- | :--- | :--- |
| `GET` | `/organizations/{org_id}/agent-config` | `viewer` | - | `200`: `AgentConfigOut` |
| `PUT` | `/organizations/{org_id}/agent-config` | `admin` | `{"name", "system_prompt", "persona", "llm_provider", "llm_model", "temperature", "max_tokens", "confidence_threshold", "auto_escalate_threshold", "enabled_features", "is_active"}` | `200`: `AgentConfigOut` |
| `GET` | `/organizations/{org_id}/agent-runs` | `viewer` | `?conversation_id=&status=&limit=&offset=` | `200`: `Paginated[AgentRunSummaryOut]` |
| `GET` | `/organizations/{org_id}/agent-runs/{run_id}` | `viewer` | - | `200`: `AgentRunDetailOut` (includes `plan`, `verification_result`, `tool_executions[]`) |

---

## 5. Knowledge Base Endpoints

| Method | Path | Min Role | Request Body / Query | Response |
| :--- | :--- | :--- | :--- | :--- |
| `POST` | `/organizations/{org_id}/documents` | `admin` | JSON (`title`, `source_type="manual"`, `content`) | `201`: `DocumentOut` (`status="indexed"`) |
| `POST` | `/organizations/{org_id}/documents/upload` | `admin` | `multipart/form-data` (`file`, `title`?) | `201`: `DocumentOut` (`status="indexed"`) |
| `GET` | `/organizations/{org_id}/documents` | `viewer` | `?status=&limit=&offset=` | `200`: `Paginated[DocumentOut]` |
| `GET` | `/organizations/{org_id}/documents/{doc_id}` | `viewer` | - | `200`: `DocumentOut` |
| `DELETE` | `/organizations/{org_id}/documents/{doc_id}` | `admin` | - | `204 No Content` |
| `POST` | `/organizations/{org_id}/documents/{doc_id}/reindex` | `admin` | - | `202`: `DocumentOut` |
| `POST` | `/organizations/{org_id}/knowledge/search` | `viewer` | `{"query", "top_k": 5}` | `200`: `{"results": [{"document_id", "title", "chunk_id", "content", "snippet", "score"}]}` |

---

## 6. Tools Registry Endpoints

| Method | Path | Min Role | Request Body | Response |
| :--- | :--- | :--- | :--- | :--- |
| `POST` | `/organizations/{org_id}/tools` | `admin` | `{"name", "slug", "description", "tool_type", "endpoint_url"?, "http_method"?, "input_schema", "output_schema"?, "auth_config"?, "required_permission", "risk_level", "requires_approval", "timeout_ms"}` | `201`: `ToolOut` (secrets masked) |
| `GET` | `/organizations/{org_id}/tools` | `viewer` | - | `200`: `list[ToolOut]` |
| `GET` | `/organizations/{org_id}/tools/{tool_id}` | `viewer` | - | `200`: `ToolOut` |
| `PATCH` | `/organizations/{org_id}/tools/{tool_id}` | `admin` | Partial `ToolUpdateIn` | `200`: `ToolOut` |
| `DELETE` | `/organizations/{org_id}/tools/{tool_id}` | `admin` | - | `204 No Content` |
| `POST` | `/organizations/{org_id}/tools/{tool_id}/test` | `admin` | `{"input_payload": {...}, "conversation_id"?}` | `200`: `{"success", "status", "output_payload", "duration_ms", "error"?, "requires_approval", "approval_id"?}` |

---

## 7. Admin Conversations, Approvals & Escalations

### 7.1 Admin Conversations
| Method | Path | Min Role | Request Body / Query | Response |
| :--- | :--- | :--- | :--- | :--- |
| `GET` | `/organizations/{org_id}/conversations` | `viewer` | `?status=&priority=&assigned_user_id=&limit=&offset=` | `200`: `Paginated[ConversationOut]` |
| `GET` | `/organizations/{org_id}/conversations/{conv_id}` | `viewer` | - | `200`: `ConversationDetailOut` |
| `PATCH` | `/organizations/{org_id}/conversations/{conv_id}` | `agent` | `{"status"?, "priority"?, "assigned_user_id"?}` | `200`: `ConversationOut` |
| `GET` | `/organizations/{org_id}/conversations/{conv_id}/messages` | `viewer` | `?limit=&offset=` | `200`: `Paginated[MessageOut]` |
| `POST` | `/organizations/{org_id}/conversations/{conv_id}/messages` | `agent` | `{"content"}` | `201`: `MessageOut` (`sender_type="human_agent"`) |

### 7.2 Human Approvals
| Method | Path | Min Role | Request Body / Query | Response |
| :--- | :--- | :--- | :--- | :--- |
| `GET` | `/organizations/{org_id}/approvals` | `viewer` | `?status=pending` | `200`: `list[ApprovalRequestOut]` |
| `GET` | `/organizations/{org_id}/approvals/{approval_id}` | `viewer` | - | `200`: `ApprovalRequestOut` |
| `POST` | `/organizations/{org_id}/approvals/{approval_id}/approve` | `agent` | `{"note"?}` | `200`: `ApprovalRequestOut` (linked tool execution runs once) |
| `POST` | `/organizations/{org_id}/approvals/{approval_id}/reject` | `agent` | `{"note"}` | `200`: `ApprovalRequestOut` (linked execution marked rejected) |

### 7.3 Escalations
| Method | Path | Min Role | Request Body / Query | Response |
| :--- | :--- | :--- | :--- | :--- |
| `GET` | `/organizations/{org_id}/escalations` | `viewer` | `?status=&assigned_to=&limit=&offset=` | `200`: `Paginated[EscalationOut]` |
| `GET` | `/organizations/{org_id}/escalations/{esc_id}` | `viewer` | - | `200`: `EscalationOut` |
| `PATCH` | `/organizations/{org_id}/escalations/{esc_id}` | `agent` | `{"status"?, "assigned_to"?, "resolution_notes"?}` | `200`: `EscalationOut` |

---

## 8. Customer Portal / Widget Endpoints

Scoped strictly to `{org_slug}` and the authenticated `customer_id`.

| Method | Path | Auth | Request Body | Response |
| :--- | :--- | :--- | :--- | :--- |
| `POST` | `/portal/{org_slug}/sessions` | Public | `{"external_id"?, "email"?, "name"?}` | `200`: `{"customer_token", "customer": CustomerOut, "organization": {"id", "name", "slug"}}` |
| `GET` | `/portal/{org_slug}/conversations` | Customer | `?limit=&offset=` | `200`: `Paginated[PortalConversationOut]` |
| `POST` | `/portal/{org_slug}/conversations` | Customer | `{"subject"?, "initial_message"}` | `201`: `{"conversation": PortalConversationOut, "messages": list[MessageOut], "agent_run": AgentRunSummaryOut}` |
| `GET` | `/portal/{org_slug}/conversations/{conv_id}` | Customer | - | `200`: `{"conversation": PortalConversationOut, "messages": list[MessageOut]}` |
| `POST` | `/portal/{org_slug}/conversations/{conv_id}/messages` | Customer | `{"content"}` | `201`: `{"customer_message": MessageOut, "ai_message": MessageOut?, "agent_run": AgentRunSummaryOut}` |
| `POST` | `/portal/{org_slug}/conversations/{conv_id}/escalate` | Customer | `{"reason"?}` | `200`: `{"conversation": PortalConversationOut, "escalation": EscalationOut}` |
| `POST` | `/portal/{org_slug}/conversations/{conv_id}/feedback` | Customer | `{"rating": 1..5, "resolved_issue": bool, "comment"?}` | `201`: `FeedbackOut` |

---

## 9. Analytics & Audit Logs Endpoints

| Method | Path | Min Role | Query | Response |
| :--- | :--- | :--- | :--- | :--- |
| `GET` | `/organizations/{org_id}/analytics/overview` | `viewer` | `?from=&to=` | `200`: `{"total_conversations", "ai_resolved_count", "ai_resolution_rate", "escalation_rate", "avg_agent_latency_ms", "avg_csat_rating", "pending_approvals"}` |
| `GET` | `/organizations/{org_id}/analytics/agent-performance` | `viewer` | `?from=&to=` | `200`: `{"runs_by_status": {}, "top_intents": [], "avg_confidence", "tool_success_rate", "daily_volume": []}` |
| `GET` | `/organizations/{org_id}/audit-logs` | `viewer` | `?action=&actor_type=&limit=&offset=` | `200`: `Paginated[AuditLogOut]` |

---

## 10. Sequence Diagram: Customer Turn & Approval Resume

```mermaid
sequenceDiagram
    actor Customer
    participant Portal as Customer UI
    participant API as FastAPI (/api/v1)
    participant LG as LangGraph Runtime
    participant DB as PostgreSQL
    actor Agent as Human Support Agent

    Customer->>Portal: Sends support message
    Portal->>API: POST /portal/{slug}/conversations/{id}/messages
    API->>DB: Save customer message + create AgentRun
    API->>LG: Invoke graph (thread_id=org:{org}:conv:{id})
    LG->>DB: Vector search chunks (WHERE organization_id=...)
    LG->>LG: Validate tool permissions -> requires_approval=true
    LG->>DB: Save ApprovalRequest + interrupt checkpoint
    LG-->>API: Interrupted (status=waiting_approval)
    API-->>Portal: 201 {status: "waiting_approval", message: "Pending specialist approval"}

    Agent->>API: POST /organizations/{org_id}/approvals/{app_id}/decision (approved)
    API->>DB: Verify RBAC & update ApprovalRequest
    API->>LG: Resume graph Command(resume="approved")
    LG->>LG: Execute external tool + verify response
    LG->>DB: Persist AI response & update AgentRun(completed)
    API-->>Agent: 200 {approval: approved, agent_run: completed}
```
