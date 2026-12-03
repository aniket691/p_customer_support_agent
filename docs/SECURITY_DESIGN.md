# Security Design Document

**Project:** AegisSupport — Autonomous AI Customer Support SaaS  
**Phase:** Phase 0 (Architecture & Documentation)

---

## 1. Threat Model & Security Objectives

AegisSupport handles multi-tenant business documentation, external business API credentials, customer conversations, and autonomous AI tool calls. The primary threats mitigated by design are:

1. **Cross-Tenant Data Leakage:** Accessing another organization's conversations, knowledge chunks, tools, or agent configs.
2. **Prompt Injection & Unauthorized Tool Execution:** Malicious customer inputs attempting to trick the LLM into invoking privileged tools, exfiltrating secrets, or overriding system policies.
3. **SSRF & Arbitrary Network Egress:** Malicious or misconfigured webhook/HTTP tool URLs targeting internal cloud metadata (`169.254.169.254`), `localhost`, or private RFC1918 networks.
4. **Unsafe Document Ingestion:** Uploading polyglot/malicious files, oversized payloads, or path-traversal filenames.
5. **Credential & Session Compromise:** Weak password hashing, unrevoked refresh tokens, or plaintext tool API keys at rest.

---

## 2. Authentication & Session Management

### 2.1 Business Users
- **Password Hashing:** `Argon2id` via `argon2-cffi` / `pwdlib` with memory-hard parameters. Passwords must meet minimum length (12 chars) and complexity checks.
- **Access Tokens:** Short-lived JWT (`HS256` or `RS256`, TTL = 15 minutes) containing `sub` (`user_id`), `sid` (`session_id`), `iat`, `exp`, and `type: "access"`. Never stores mutable permissions inside long-lived tokens; RBAC roles are resolved server-side per organization request.
- **Refresh Tokens:** Cryptographically random 256-bit opaque token stored in an `HttpOnly`, `Secure`, `SameSite=Lax` cookie, with its `SHA-256` hash persisted in `user_sessions`.
- **Refresh Token Rotation & Reuse Detection:** Every `/api/v1/auth/refresh` rotates the token. If a previously rotated/revoked token hash is replayed, the entire session family (`user_sessions.id`) is immediately revoked.

### 2.2 Customer Portal / Widget Sessions
- Customers authenticate or initialize a session against a specific `org_slug` via `POST /api/v1/portal/{org_slug}/sessions`.
- Issued a customer-scoped JWT (`type: "customer"`, `sub: customer_id`, `org_id: organization_id`, short/moderate TTL) bound strictly to that single `organization_id` and `customer_id`.
- Customer tokens are rejected on all `/api/v1/organizations/*` admin endpoints.

---

## 3. Multi-Tenant Isolation & RBAC

### 3.1 Mandatory Tenant Scoping
- Every admin endpoint extracts `org_id` from the URL path `/api/v1/organizations/{org_id}/...` and resolves a FastAPI dependency `require_org_membership(org_id, user, min_role/permission)`.
- All repository methods accept `organization_id: UUID` explicitly and filter every `SELECT`, `UPDATE`, `DELETE`, and `pgvector` similarity query by `organization_id`.
- Attempting to access a resource ID belonging to another organization returns `404 Not Found` (preventing resource ID enumeration) or `403 Forbidden` if membership is absent.

### 3.2 Role-Based Access Control (RBAC) Matrix

| Capability / Resource | `owner` | `admin` | `agent` | `viewer` |
| :--- | :---: | :---: | :---: | :---: |
| View org details & members | Yes | Yes | Yes | Yes |
| Update org settings / suspend | Yes | No | No | No |
| Invite/remove members & change roles | Yes | Yes (non-owner) | No | No |
| Manage `agent_configs` | Yes | Yes | No | No |
| Upload / delete / reindex KB documents | Yes | Yes | No | No |
| Search KB (read/test) | Yes | Yes | Yes | Yes |
| Register / edit / delete `tools` | Yes | Yes | No | No |
| View conversations & agent runs | Yes | Yes | Yes | Yes |
| Send human reply in conversations | Yes | Yes | Yes | No |
| Approve / reject `approval_requests` | Yes | Yes | Yes | No |
| Assign / resolve `escalations` | Yes | Yes | Yes | No |
| View analytics & `audit_logs` | Yes | Yes | Yes | Yes |

---

## 4. Autonomous Agent & Tool Execution Security

```mermaid
flowchart LR
    LLM["LLM Proposes Tool Call<br/>(Untrusted Proposal)"] --> Schema["1. JSON Schema Validation<br/>(Strict Types & Bounds)"]
    Schema --> Policy["2. Backend Permission Gate<br/>(is_enabled, org match, RBAC policy)"]
    Policy --> ApprovalCheck{"3. Risk / Approval Check<br/>(requires_approval or risk=high?)"}
    ApprovalCheck -- "Yes" --> Human["LangGraph interrupt()<br/>Wait for Human Decision"]
    Human -- "Rejected / Expired" --> Abort["Abort Execution & Escalate"]
    Human -- "Approved" --> SSRF["4. SSRF & Egress Guard"]
    ApprovalCheck -- "No (Low Risk)" --> SSRF
    SSRF --> Exec["5. Decrypt Secret & Execute<br/>(Timeout + Idempotency Key)"]
    Exec --> Sanitize["6. Sanitize Output & Audit Log"]
```

### Key Safeguards
1. **Zero LLM Trust:** The LLM never receives database credentials, tool auth headers/tokens, or system internal URLs. It sees only tool `slug`, `description`, and `input_schema`.
2. **Deterministic Backend Validation:** `ToolPermissionService` checks in Python that:
   - The `tool_id` belongs to the active `organization_id` and `is_enabled == True`.
   - The input arguments strictly satisfy `tool.input_schema` (via `jsonschema`), rejecting unknown fields (`additionalProperties: false` recommended).
   - Rate limits per conversation and per organization are not exceeded.
3. **Human-in-the-Loop Gate:** Any tool with `requires_approval == True` or `risk_level == 'high'` cannot execute autonomously; the backend forces `ApprovalRequest` creation and pauses LangGraph execution.
4. **Secret Encryption at Rest:** `tools.auth_config_encrypted` is encrypted using authenticated symmetric encryption (AES-GCM / Fernet) with a key supplied via environment variable (`APP_ENCRYPTION_KEY`), never logged or returned in API responses (API returns masked indicators only).
5. **SSRF Protection:** Before executing external `http_api` or `webhook` tools, DNS resolution is inspected to block loopback (`127.0.0.0/8`, `::1`), link-local (`169.254.0.0/16`), private IPv4/IPv6 ranges (`10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`, `fc00::/7`), and non-HTTPS schemes (in production). HTTP redirects are disabled or re-validated.
6. **Prompt Injection Defense:** Retrieved KB chunks and tool outputs are wrapped in explicit data delimiters in prompts, instructed as untrusted data rather than instructions, and final AI outputs pass through `verify_response` before delivery.

---

## 5. Safe Document Processing

- **Allowlisted Types:** Only `.pdf`, `.txt`, `.md`, and `.csv` (configurable) are accepted.
- **Validation:** Verify file size limit (e.g., max 15 MB), inspect magic bytes (`python-magic` / header signatures) rather than trusting file extension or `Content-Type` alone, and sanitize filenames into UUID-based object keys (`{organization_id}/{document_id}`).
- **Safe Extraction:** Use pure-Python parsers (`pypdf` / `markdown-it-py`) without shell execution (`subprocess`) or macro/script evaluation; strip control characters and null bytes before chunking.
- **Worker Isolation:** Parsing and embedding run in the background worker with memory/time bounds so malformed documents cannot crash the API server.

---

## 6. Input Validation, Rate Limiting & Audit Logging

- **Input Validation:** All endpoints enforce strict Pydantic v2 models (`extra="forbid"` on request DTOs where appropriate).
- **Rate Limiting:** Redis sliding-window limits on `/auth/login`, `/auth/register`, `/portal/{org_slug}/sessions`, and `/portal/{org_slug}/conversations/{id}/messages` to protect against brute force and LLM cost abuse.
- **CORS & Security Headers:** Explicit allowlisted frontend origins, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, and strict CSP in production.
- **Audit Trail:** All security-sensitive events (`auth.login_failed`, `member.added`, `member.role_changed`, `tool.created`, `tool.executed`, `approval.approved`, `approval.rejected`, `escalation.resolved`, `document.deleted`) write an immutable record to `audit_logs` with `organization_id`, `actor_type`, `actor_id`, `ip_address`, and redacted `details`.
