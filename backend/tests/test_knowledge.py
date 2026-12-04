"""Tests for the M3 knowledge base (RAG) and citation flow."""

from __future__ import annotations

import pytest
from httpx import AsyncClient

from app.ai.dependencies import get_llm_factory
from app.ai.providers import LLMResponse
from app.ai.schemas import IntentResult, PlanResult, PlanStep, VerificationResult
from app.services.knowledge_service import chunk_text

STRONG_PASSWORD = "StrongPassword123!"
REFUND_POLICY = (
    "Refund policy: customers can request a refund within 30 days of purchase. "
    "Refunds are processed back to the original payment method within 5 business days."
)


class StubLLM:
    """Deterministic provider that lets the real workflow run offline."""

    async def generate(
        self,
        messages: list[dict[str, str]],
        *,
        model: str | None = None,
        temperature: float = 0.2,
        max_tokens: int = 1024,
    ) -> LLMResponse:
        return LLMResponse(content="Refunds are processed within 5 business days.", model="stub")

    async def generate_structured(
        self,
        messages: list[dict[str, str]],
        schema: type,
        *,
        model: str | None = None,
        temperature: float = 0.0,
    ):
        if schema is IntentResult:
            return IntentResult(
                intent="refund_policy",
                goal="Understand the refund policy",
                needs_human=False,
                confidence=0.9,
            )
        if schema is PlanResult:
            return PlanResult(
                steps=[PlanStep(action="respond", description="Explain the policy")],
                needs_retrieval=True,
            )
        if schema is VerificationResult:
            return VerificationResult(passed=True, resolved=True, confidence=0.9, issues=[])
        raise TypeError(f"Unsupported schema: {schema!r}")


async def _register(client: AsyncClient, *, email: str, org_name: str) -> dict:
    res = await client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": STRONG_PASSWORD,
            "full_name": "Knowledge Tester",
            "organization_name": org_name,
        },
    )
    assert res.status_code == 201, res.text
    return res.json()


def _headers(account: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {account['access_token']}"}


def test_chunk_text_splits_long_documents_with_overlap() -> None:
    text = " ".join(f"Sentence number {index} about support policy." for index in range(60))
    chunks = chunk_text(text, size=200, overlap=40)

    assert len(chunks) > 1
    assert all(chunk.strip() for chunk in chunks)
    assert all(len(chunk) <= 200 for chunk in chunks)


@pytest.mark.asyncio
async def test_document_ingest_search_and_tenant_isolation(client: AsyncClient) -> None:
    tenant_a = await _register(client, email="kb-a@acme.io", org_name="KB Tenant A")
    tenant_b = await _register(client, email="kb-b@beta.io", org_name="KB Tenant B")
    headers_a = _headers(tenant_a)
    headers_b = _headers(tenant_b)
    org_a = tenant_a["organization"]["id"]
    org_b = tenant_b["organization"]["id"]

    created = await client.post(
        f"/api/v1/organizations/{org_a}/documents",
        headers=headers_a,
        json={"title": "Refund Policy", "content": REFUND_POLICY},
    )
    assert created.status_code == 201, created.text
    document = created.json()
    assert document["status"] == "indexed"
    assert document["chunk_count"] >= 1

    listed = await client.get(f"/api/v1/organizations/{org_a}/documents", headers=headers_a)
    assert listed.status_code == 200, listed.text
    assert listed.json()["total"] == 1
    assert listed.json()["items"][0]["title"] == "Refund Policy"

    search_a = await client.post(
        f"/api/v1/organizations/{org_a}/knowledge/search",
        headers=headers_a,
        json={"query": "What is the refund policy?", "top_k": 5},
    )
    assert search_a.status_code == 200, search_a.text
    results_a = search_a.json()["results"]
    assert results_a
    assert results_a[0]["title"] == "Refund Policy"
    assert "30 days" in results_a[0]["content"]

    # Tenant B has no documents, so it cannot retrieve Tenant A's knowledge.
    search_b = await client.post(
        f"/api/v1/organizations/{org_b}/knowledge/search",
        headers=headers_b,
        json={"query": "What is the refund policy?", "top_k": 5},
    )
    assert search_b.status_code == 200, search_b.text
    assert search_b.json()["results"] == []


@pytest.mark.asyncio
async def test_agent_turn_attaches_citations(client: AsyncClient, app) -> None:
    app.dependency_overrides[get_llm_factory] = lambda: lambda: StubLLM()

    account = await _register(client, email="rag@acme.io", org_name="RAG Org")
    slug = account["organization"]["slug"]
    org_id = account["organization"]["id"]
    headers = _headers(account)

    created_doc = await client.post(
        f"/api/v1/organizations/{org_id}/documents",
        headers=headers,
        json={"title": "Refund Policy", "content": REFUND_POLICY},
    )
    assert created_doc.status_code == 201, created_doc.text

    conversation = await client.post(
        f"/api/v1/portal/{slug}/conversations",
        headers=headers,
        json={"subject": "Refund question"},
    )
    assert conversation.status_code == 201, conversation.text
    conv_id = conversation.json()["id"]

    turn = await client.post(
        f"/api/v1/portal/{slug}/conversations/{conv_id}/messages",
        headers=headers,
        json={"content": "What is the refund policy?"},
    )
    assert turn.status_code == 201, turn.text
    body = turn.json()

    citations = body["ai_message"]["citations"]
    assert citations
    assert citations[0]["title"] == "Refund Policy"
    assert "30 days" in citations[0]["snippet"]
    assert body["agent_run"]["citations"] == citations
    assert body["agent_run"]["conversation_status"] == "resolved"
    assert body["agent_run"]["verification"]["resolved"] is True
    assert any("retrieve=1" in line for line in body["agent_run"]["trace"])

    detail = await client.get(f"/api/v1/portal/{slug}/conversations/{conv_id}", headers=headers)
    assert detail.status_code == 200, detail.text
    ai_messages = [m for m in detail.json()["messages"] if m["sender_type"] == "ai"]
    assert ai_messages[0]["citations"][0]["title"] == "Refund Policy"


@pytest.mark.asyncio
async def test_document_upload_and_delete(client: AsyncClient) -> None:
    account = await _register(client, email="upload@acme.io", org_name="Upload Org")
    headers = _headers(account)
    org_id = account["organization"]["id"]

    upload = await client.post(
        f"/api/v1/organizations/{org_id}/documents/upload",
        headers=headers,
        files={
            "file": (
                "return-policy.md",
                b"# Returns\n\nReturns are accepted for 14 days.",
                "text/markdown",
            )
        },
    )
    assert upload.status_code == 201, upload.text
    document = upload.json()
    assert document["source_type"] == "upload"
    assert document["file_name"] == "return-policy.md"
    assert document["status"] == "indexed"

    deleted = await client.delete(
        f"/api/v1/organizations/{org_id}/documents/{document['id']}", headers=headers
    )
    assert deleted.status_code == 204, deleted.text

    listed = await client.get(f"/api/v1/organizations/{org_id}/documents", headers=headers)
    assert listed.json()["total"] == 0


@pytest.mark.asyncio
async def test_reindex_document_rebuilds_chunks(client: AsyncClient) -> None:
    account = await _register(client, email="reindex@acme.io", org_name="Reindex Org")
    headers = _headers(account)
    org_id = account["organization"]["id"]

    created = await client.post(
        f"/api/v1/organizations/{org_id}/documents",
        headers=headers,
        json={"title": "Shipping", "content": "Standard shipping takes 3 to 5 business days."},
    )
    assert created.status_code == 201, created.text
    document = created.json()
    assert document["chunk_count"] == 1

    reindexed = await client.post(
        f"/api/v1/organizations/{org_id}/documents/{document['id']}/reindex",
        headers=headers,
    )
    assert reindexed.status_code == 202, reindexed.text
    assert reindexed.json()["status"] == "indexed"
    assert reindexed.json()["chunk_count"] == 1

    search = await client.post(
        f"/api/v1/organizations/{org_id}/knowledge/search",
        headers=headers,
        json={"query": "How long does shipping take?", "top_k": 3},
    )
    assert search.status_code == 200, search.text
    assert search.json()["results"][0]["title"] == "Shipping"
