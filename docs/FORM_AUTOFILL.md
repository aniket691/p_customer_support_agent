# Form Autofill Extension

**Status:** MVP implemented (backend API + Chrome MV3 extension)  
**Goal:** let support staff fill any external web form with AegisSupport ticket
and customer data, without copy/paste.

## 1. Why one extension, not generated extensions

Two designs were considered:

| Design | Pros | Cons |
| --- | --- | --- |
| **Config-driven extension + per-domain profiles** (chosen) | One reviewable codebase; least-privilege permissions; profiles are data, not code; instant updates | Field mapping must be configured or inferred |
| Generated extension per customer/site | Can hard-code selectors | Every generated package must be reviewed, signed, distributed, and updated; one bad selector needs a new release; large supply-chain and privacy surface |

The config-driven model gives the same per-site behaviour as generated
extensions because the profile is selected by domain at request time. A future
"export profile" or "publish to Chrome Web Store" feature can build on this
without generating arbitrary code.

## 2. Architecture

```
┌────────────────────┐   field metadata    ┌────────────────────────────┐
│ Chrome MV3 popup    │ ──────────────────► │ POST /organizations/{id}/   │
│ activeTab+scripting │                     │      autofill/suggest       │
│                     │ ◄────────────────── │ tenant-scoped suggestions   │
└─────────┬───────────┘   suggested values  └─────────────┬──────────────┘
          │ fills with native setters                      │
          ▼                                               ▼
   External web form                            form_profiles + audit_logs
```

- The extension injects `collectFormFields` and `fillFormFields` on demand
  with `chrome.scripting.executeScript` under `activeTab`. There is no
  persistent content script and no `<all_urls>` permission by default.
- The backend resolves a `form_profiles` row for `(organization_id, domain)`,
  then falls back to deterministic heuristics.
- Suggestions are returned, reviewed in the popup, and only then written into
  the page. The extension never clicks submit.

## 3. Data model

`form_profiles`:

| Column | Notes |
| --- | --- |
| `id` | UUID |
| `organization_id` | Tenant FK, cascade delete |
| `name` | Display name |
| `domain` | Normalised host, unique per organization |
| `field_mappings` | JSON object: field key → token |
| `is_active` | Inactive profiles are ignored |
| `created_by` | Staff user FK |
| `created_at` / `updated_at` | Timestamps |

Migration: `backend/alembic/versions/20261212_0011_form_profiles.py`.

## 4. API

All routes require a staff access token and organization membership.

| Method | Path | Role |
| --- | --- | --- |
| `GET` | `/api/v1/organizations/{org_id}/form-profiles` | viewer+ |
| `POST` | `/api/v1/organizations/{org_id}/form-profiles` | admin+ |
| `GET` | `/api/v1/organizations/{org_id}/form-profiles/{profile_id}` | viewer+ |
| `PATCH` | `/api/v1/organizations/{org_id}/form-profiles/{profile_id}` | admin+ |
| `DELETE` | `/api/v1/organizations/{org_id}/form-profiles/{profile_id}` | admin+ |
| `POST` | `/api/v1/organizations/{org_id}/autofill/suggest` | agent+ |

Suggest request:

```json
{
  "domain": "crm.example.com",
  "page_url": "https://crm.example.com/leads/new",
  "conversation_id": "uuid",
  "fields": [
    {
      "key": "email",
      "name": "email",
      "field_id": "lead-email",
      "label": "Email address",
      "placeholder": "name@company.com",
      "field_type": "email",
      "autocomplete": "email",
      "tag": "input",
      "options": [],
      "contenteditable": false
    }
  ]
}
```

Suggest response:

```json
{
  "profile_id": "uuid",
  "suggestions": [
    {
      "key": "email",
      "value": "cara@example.com",
      "source": "customer.email",
      "confidence": 0.9
    }
  ],
  "unmapped": ["favorite_color"]
}
```

## 5. Supported tokens

`organization.name`, `organization.slug`, `agent.name`, `agent.email`,
`customer.id`, `customer.name`, `customer.first_name`, `customer.last_name`,
`customer.email`, `customer.external_id`, `ticket.id`, `ticket.subject`,
`ticket.status`, `ticket.priority`, `ticket.summary`, and `literal:<text>`.

## 6. Security and privacy

- Field metadata only; typed values and page HTML are never uploaded.
- Sensitive controls are filtered in the page and again on the server:
  password, hidden, file, submit, button, reset, image, checkbox, radio, plus
  labels containing password/OTP/CVV/card/SSN/secret/token terms.
- No auto-submit.
- Access token lives in `chrome.storage.session`, not `localStorage`.
- Every suggestion writes an audit entry with counts and domain only.
- Tenant isolation is enforced in both profile CRUD and context resolution;
  cross-tenant IDs return `404`.

## 7. Roadmap

1. Admin UI for managing profiles (the API is ready).
2. Optional AI mapping for free-text fields using the existing LLM provider
   and RAG context.
3. Per-field approval for low-confidence suggestions.
4. Profile import/export and a shared template gallery.
5. Firefox/Edge packaging.
6. Optional "publish profile" flow instead of generating per-site extension
   code.
