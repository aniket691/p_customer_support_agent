"""Deterministic tool permission gate.

The LLM only proposes tool calls. This module decides whether a proposal may
run, based on tenant ownership, enablement, the operator's role, and the
tool's declared risk. It never trusts model output for authorization.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from app.models.organization import OrgRole
from app.models.tool import Tool

# Least-privilege role map. Unknown permissions fail closed.
_PERMISSION_ROLES: dict[str, set[OrgRole]] = {
    "tools:execute": {OrgRole.OWNER, OrgRole.ADMIN, OrgRole.AGENT},
    "tools:manage": {OrgRole.OWNER, OrgRole.ADMIN},
    "tools:approve": {OrgRole.OWNER, OrgRole.ADMIN, OrgRole.AGENT},
}

_ROLE_RANK = {
    OrgRole.OWNER: 4,
    OrgRole.ADMIN: 3,
    OrgRole.AGENT: 2,
    OrgRole.VIEWER: 1,
}


class ToolPermissionService:
    """Checks tenant ownership, enablement, role permission, and approval need."""

    @staticmethod
    def role_allows(role: OrgRole, permission: str) -> bool:
        allowed = _PERMISSION_ROLES.get(permission)
        if allowed is None:
            return False
        return role in allowed

    @classmethod
    def requires_human_approval(cls, tool: Tool) -> bool:
        return bool(tool.requires_approval or tool.risk_level == "high")

    @classmethod
    def check_tool_access(
        cls,
        *,
        tool: Tool,
        organization_id: UUID,
        role: OrgRole,
    ) -> dict[str, Any]:
        """Return an authorization decision for a tool proposal."""
        if tool.organization_id != organization_id:
            return {
                "can_execute": False,
                "requires_approval": False,
                "permission_error": "Tool not found or not accessible.",
            }
        if not tool.is_enabled:
            return {
                "can_execute": False,
                "requires_approval": False,
                "permission_error": "Tool is disabled.",
            }
        if not cls.role_allows(role, tool.required_permission):
            return {
                "can_execute": False,
                "requires_approval": False,
                "permission_error": "You do not have permission to execute this tool.",
            }
        return {
            "can_execute": True,
            "requires_approval": cls.requires_human_approval(tool),
            "permission_error": None,
        }

    @classmethod
    def can_manage_tools(cls, role: OrgRole) -> bool:
        return _ROLE_RANK[role] >= _ROLE_RANK[OrgRole.ADMIN]
