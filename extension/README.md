# AegisSupport Autofill (Chrome MV3)

A least-privilege browser extension that previews and fills external web forms
from AegisSupport ticket data. It is **config-driven**: one extension serves
every site, and per-domain profiles decide how fields map to tenant data.

## What it does

1. You sign in with your staff account (access token is kept in
   `chrome.storage.session` and clears when the browser closes).
2. Open a normal web page and click **Scan page & suggest**.
3. The extension reads only field metadata (label, name, type, options) and
   sends it to `POST /api/v1/organizations/{org_id}/autofill/suggest`.
4. AegisSupport returns suggested values from the selected ticket/customer.
5. You review, untick anything wrong, then click **Fill selected fields**.

The extension **never submits the form** and never fills passwords, payment
data, OTPs, file inputs, checkboxes, or radio buttons.

## Install (development)

1. Start the backend on `http://localhost:8000`.
2. Open `chrome://extensions`, enable **Developer mode**, click
   **Load unpacked**, and select this `extension/` directory.
3. Click the extension icon, enter your staff email/password, and sign in.

For a hosted API, add its origin to `host_permissions` in `manifest.json` (or
leave the optional host permission prompt in place and approve it on first
connect).

## Profiles

Field names vary between sites. Create a profile to make mapping exact:

```http
POST /api/v1/organizations/{org_id}/form-profiles
{
  "name": "CRM lead form",
  "domain": "crm.example.com",
  "field_mappings": {
    "email": "customer.email",
    "subject": "ticket.subject",
    "company": "organization.name",
    "source": "literal:Support portal"
  }
}
```

Supported tokens:

| Token | Value |
| --- | --- |
| `organization.name` / `organization.slug` | Current organization |
| `agent.name` / `agent.email` | Signed-in staff user |
| `customer.id` / `customer.name` / `customer.email` / `customer.external_id` | Selected customer |
| `customer.first_name` / `customer.last_name` | Split from the customer name |
| `ticket.id` / `ticket.subject` / `ticket.status` / `ticket.priority` / `ticket.summary` | Selected conversation |
| `literal:<text>` | Fixed text |

Without a profile, deterministic heuristics still handle common
`autocomplete`, `name`, and label values such as email, name, company, subject,
status, and reference number.

## Security model

- `activeTab` + `scripting` only; no persistent content script and no
  `<all_urls>` host permission by default.
- Field metadata only: typed values and page HTML never leave the tab.
- Token stays in session storage.
- Sensitive fields are filtered twice: in the page and on the server.
- Every suggestion request is written to the tenant audit log (counts only).
- Manual review and manual submit are always required.
