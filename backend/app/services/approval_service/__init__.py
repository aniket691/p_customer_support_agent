"""Approval service for managing human approval requests.

Handles creation, review, and resolution of approval requests for sensitive tool executions.
"""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.approval_request import ApprovalRequest


class ApprovalService:
    """Service layer for approval management."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def create_approval_request(
        self,
        tool_execution_id: UUID,
        conversation_id: UUID,
        agent_run_id: UUID,
        tool_slug: str,
        input_payload: dict,
        organization_id: UUID,
        risk_level: str,
        required_permission: str,
    ) -> dict:
        """Create a new approval request."""
        from uuid import uuid4

        approval_id = uuid4()

        await self.db.execute(
            insert(ApprovalRequest).values(
                id=approval_id,
                organization_id=organization_id,
                conversation_id=conversation_id,
                agent_run_id=agent_run_id,
                tool_execution_id=tool_execution_id,
                requested_action=f"{tool_slug} execution",
                reason=f"Auto-approved tool: {tool_slug}",
                risk_level=risk_level,
                payload_preview=self._mask_sensitive_fields(input_payload),
                status="pending",
                created_at=datetime.now(UTC),
            )
        )

        return {
            "approval_id": str(approval_id),
            "status": "pending",
            "tool_slug": tool_slug,
            "risk_level": risk_level,
        }

    def _mask_sensitive_fields(self, payload: dict) -> dict:
        """Mask sensitive fields in the payload preview."""
        masked = dict(payload)
        # Remove common secret keys
        for key in list(masked.keys()):
            if key.lower() in ("api_key", "secret", "password", "token", "credential"):
                masked[key] = "***MASKED***"
        return masked

    async def approve_approval(self, approval_id: UUID, reviewer_id: UUID) -> dict:
        """Approve an approval request."""
        await self.db.execute(
            update(ApprovalRequest)
            .where(ApprovalRequest.id == approval_id)
            .values(
                status="approved",
                reviewed_by=reviewer_id,
                reviewed_at=datetime.now(UTC),
            )
        )

        return {"approval_id": str(approval_id), "decision": "approved"}

    async def reject_approval(
        self, approval_id: UUID, reviewer_id: UUID, note: str | None = None
    ) -> dict:
        """Reject an approval request."""
        await self.db.execute(
            update(ApprovalRequest)
            .where(ApprovalRequest.id == approval_id)
            .values(
                status="rejected",
                reviewed_by=reviewer_id,
                reviewed_at=datetime.now(UTC),
                review_note=note,
            )
        )

        return {"approval_id": str(approval_id), "decision": "rejected"}

    async def get_approval(self, approval_id: UUID) -> dict | None:
        """Get an approval request by ID."""
        result = await self.db.execute(
            select(ApprovalRequest).where(ApprovalRequest.id == approval_id)
        )
        req = result.scalar_one_or_none()

        if req is None:
            return None

        return {
            "approval_id": str(req.id),
            "status": req.status,
            "tool_slug": "unknown",  # would be stored separately
            "risk_level": req.risk_level,
            "decision": None,
        }
