from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.models.organization import OrgRole, OrgStatus
from app.schemas.auth import StrictSchema


class OrganizationCreateRequest(StrictSchema):
    name: str = Field(min_length=2, max_length=120)
    slug: str | None = Field(default=None, min_length=2, max_length=80, pattern=r"^[a-z0-9-]+$")


class OrganizationUpdateRequest(StrictSchema):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    status: OrgStatus | None = None
    settings: dict[str, Any] | None = None


class OrganizationDetailOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    slug: str
    status: str
    settings: dict[str, Any]


class OrganizationDetailWithRoleOut(OrganizationDetailOut):
    role: str


class MemberAddRequest(StrictSchema):
    email: EmailStr
    role: OrgRole = OrgRole.AGENT


class MemberRoleUpdateRequest(StrictSchema):
    role: OrgRole


class MemberOut(BaseModel):
    id: UUID
    user_id: UUID
    email: str
    full_name: str
    role: str
    created_at: datetime
