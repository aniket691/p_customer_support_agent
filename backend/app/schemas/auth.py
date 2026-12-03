from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class StrictSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RegisterRequest(StrictSchema):
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)
    full_name: str = Field(min_length=1, max_length=120)
    organization_name: str = Field(min_length=2, max_length=120)


class LoginRequest(StrictSchema):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
    full_name: str
    is_active: bool


class OrganizationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    slug: str
    status: str


class OrganizationWithRoleOut(OrganizationOut):
    role: str


class MembershipSummaryOut(BaseModel):
    organization_id: UUID
    organization_name: str
    organization_slug: str
    role: str


class RegisterResponse(BaseModel):
    user: UserOut
    organization: OrganizationWithRoleOut
    access_token: str


class LoginResponse(BaseModel):
    user: UserOut
    organizations: list[OrganizationWithRoleOut]
    access_token: str


class RefreshResponse(BaseModel):
    access_token: str
    expires_in: int


class MeResponse(BaseModel):
    id: UUID
    email: str
    full_name: str
    memberships: list[MembershipSummaryOut]
