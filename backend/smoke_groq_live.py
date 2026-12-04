"""Live Groq + RAG verification for the consumer support portal.

Prerequisites:
    1. Store the key without echoing it (from backend/):
         powershell -ExecutionPolicy Bypass -File .\\set_groq_key.ps1
    2. Restart the backend on port 8010 (settings are cached per process).
    3. Run from backend/:
         .\\.venv\\Scripts\\python.exe smoke_groq_live.py

The script creates two fresh organizations in the dev database:
  * a "grounded" org with a refund policy in its knowledge base, and
  * an "empty" org with no knowledge at all.

It then drives the real consumer portal API and asserts that:
  * a policy question returns a cited answer containing the real policy fact;
  * a policy question with no tenant knowledge is not answered with invented
    policy and is never marked resolved.

No data is deleted. Only the key length is ever printed.
"""

from __future__ import annotations

import sys
import time

import httpx

from app.core.config import Settings

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

BASE = "http://localhost:8010/api/v1"
PASSWORD = "StrongPassword123!"

REFUND_POLICY = """Acme Widgets Refund Policy
Customers may request a full refund within 30 days of purchase.
Refunds are processed within 5 business days to the original payment method.
Opened items are eligible for store credit only.
Shipping fees are non-refundable unless the item arrived damaged.
"""


def fail(message: str) -> None:
    print(f"\nFAILED: {message}")
    raise SystemExit(1)


def register_org(client: httpx.Client, label: str, stamp: int) -> dict:
    response = client.post(
        f"{BASE}/auth/register",
        json={
            "email": f"groq-{label}-{stamp}@example.com",
            "password": PASSWORD,
            "full_name": "Groq Smoke Owner",
            "organization_name": f"Groq {label.title()} {stamp}",
        },
    )
    if response.status_code != 201:
        fail(f"staff register ({label}) HTTP {response.status_code}: {response.text[:300]}")
    return response.json()


def register_customer(client: httpx.Client, slug: str, label: str, stamp: int) -> dict:
    response = client.post(
        f"{BASE}/support/{slug}/auth/register",
        json={
            "email": f"groq-customer-{label}-{stamp}@example.com",
            "password": PASSWORD,
            "name": "Groq Smoke Customer",
        },
    )
    if response.status_code != 201:
        fail(f"customer register ({label}) HTTP {response.status_code}: {response.text[:300]}")
    return response.json()


def create_ticket(client: httpx.Client, slug: str, token: str, subject: str, message: str) -> dict:
    response = client.post(
        f"{BASE}/support/{slug}/conversations",
        headers={"Authorization": f"Bearer {token}"},
        json={"subject": subject, "initial_message": message},
    )
    if response.status_code != 201:
        fail(f"create ticket HTTP {response.status_code}: {response.text[:300]}")
    return response.json()


def send_message(client: httpx.Client, slug: str, token: str, ticket_id: str, content: str) -> dict:
    response = client.post(
        f"{BASE}/support/{slug}/conversations/{ticket_id}/messages",
        headers={"Authorization": f"Bearer {token}"},
        json={"content": content},
    )
    if response.status_code != 201:
        fail(f"agent turn HTTP {response.status_code}: {response.text[:500]}")
    return response.json()


def print_turn(title: str, payload: dict) -> None:
    ai = payload.get("ai_message") or {}
    run = payload.get("agent_run") or {}
    citations = ai.get("citations") or []
    print(f"\n=== {title} ===")
    print(f"ai answer: {ai.get('content', '')}")
    print(f"citations: {len(citations)}")
    for citation in citations:
        print(
            f"  - {citation.get('title')} "
            f"(score={citation.get('score'):.3f}): {citation.get('snippet')}"
        )
    print(f"intent: {run.get('intent')}  status: {run.get('conversation_status')}")
    print(f"verification: {run.get('verification')}")
    print(f"ai_paused: {payload.get('ai_paused')}")


def main() -> None:
    key_length = len(Settings().groq_api_key.get_secret_value().strip())
    if key_length < 20:
        print(f"GROQ_API_KEY is not set (length={key_length}).")
        print("Run this first, then restart the backend:")
        print("  powershell -ExecutionPolicy Bypass -File .\\set_groq_key.ps1")
        raise SystemExit(2)
    print(f"GROQ_API_KEY present (length={key_length})")

    stamp = int(time.time())

    with httpx.Client(timeout=120) as client:
        # ---------------------------------------------------------------
        # Grounded org: the answer must come from the knowledge base.
        # ---------------------------------------------------------------
        staff = register_org(client, "grounded", stamp)
        org = staff["organization"]
        org_id, slug = org["id"], org["slug"]
        staff_headers = {"Authorization": f"Bearer {staff['access_token']}"}
        print(f"\ngrounded org: {slug} ({org_id})")

        document = client.post(
            f"{BASE}/organizations/{org_id}/documents",
            headers=staff_headers,
            json={"title": "Refund Policy", "content": REFUND_POLICY, "source_type": "manual"},
        )
        if document.status_code != 201:
            fail(f"ingest document HTTP {document.status_code}: {document.text[:300]}")
        doc_body = document.json()
        print(f"indexed '{doc_body['title']}' in {doc_body['chunk_count']} chunk(s)")
        if doc_body["chunk_count"] < 1:
            fail("document produced no chunks")

        preview = client.post(
            f"{BASE}/organizations/{org_id}/knowledge/search",
            headers=staff_headers,
            json={"query": "refund policy how many days", "top_k": 3},
        )
        if preview.status_code != 200:
            fail(f"retrieval preview HTTP {preview.status_code}: {preview.text[:300]}")
        results = preview.json()["results"]
        if not results:
            fail("retrieval preview returned no chunks for the refund policy")
        print(f"retrieval preview: top='{results[0]['title']}' score={results[0]['score']:.3f}")

        customer = register_customer(client, slug, "grounded", stamp)
        customer_token = customer["access_token"]
        ticket = create_ticket(
            client,
            slug,
            customer_token,
            "Refund question",
            "I would like to know your refund policy.",
        )
        print(f"ticket: {ticket['ticket_ref']}")

        grounded_turn = send_message(
            client,
            slug,
            customer_token,
            ticket["id"],
            "How many days do I have to request a refund, and how long does it take?",
        )
        print_turn("grounded answer", grounded_turn)

        ai = grounded_turn.get("ai_message") or {}
        citations = ai.get("citations") or []
        answer = (ai.get("content") or "").lower()
        if not citations:
            fail("grounded answer had no citations")
        if not any("refund" in (citation.get("title") or "").lower() for citation in citations):
            fail("citations did not include the Refund Policy document")
        if "30" not in answer and "thirty" not in answer:
            fail("grounded answer did not contain the 30-day policy fact")
        if grounded_turn.get("ai_paused"):
            fail("AI was paused on a normal ticket")
        run = grounded_turn.get("agent_run") or {}
        if run.get("verification", {}).get("resolved") is not True:
            print("NOTE: the model did not mark the turn resolved; citations are still verified.")

        # ---------------------------------------------------------------
        # Empty org: no knowledge means no invented policy and no resolution.
        # ---------------------------------------------------------------
        empty_staff = register_org(client, "empty", stamp)
        empty_org = empty_staff["organization"]
        empty_slug = empty_org["slug"]
        print(f"\nempty org: {empty_slug} ({empty_org['id']})")

        empty_customer = register_customer(client, empty_slug, "empty", stamp)
        empty_token = empty_customer["access_token"]
        empty_ticket = create_ticket(
            client,
            empty_slug,
            empty_token,
            "Refund question with no KB",
            "What is your refund policy?",
        )
        empty_turn = send_message(
            client,
            empty_slug,
            empty_token,
            empty_ticket["id"],
            "How many days do I have to request a refund?",
        )
        print_turn("no-knowledge answer", empty_turn)

        empty_ai = empty_turn.get("ai_message") or {}
        empty_answer = (empty_ai.get("content") or "").lower()
        empty_citations = empty_ai.get("citations") or []
        empty_run = empty_turn.get("agent_run") or {}
        if empty_citations:
            fail("no-knowledge answer returned citations")
        if empty_run.get("verification", {}).get("resolved") is not False:
            fail("no-knowledge answer was marked resolved")
        if not (
            "find enough information" in empty_answer or "human support specialist" in empty_answer
        ):
            fail("no-knowledge answer did not use a safe fallback")

        print("\nLIVE GROQ RAG OK: grounded citations verified; no-knowledge guard verified.")


if __name__ == "__main__":
    try:
        main()
    except httpx.HTTPError as exc:
        print(f"\nHTTP error: {exc}")
        sys.exit(1)
