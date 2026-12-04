"""Consumer portal authentication schemas.

Customer sessions are tenant-scoped: a customer account belongs to exactly one
organization and receives a JWT with ``type=customer``. Staff access tokens and
customer tokens are intentionally not interchangeable.
"""

from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class StrictSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SupportOrgOut(BaseModel):
    """Public organization identity shown on the support portal."""

    name: str
    slug: str


class CustomerRegisterRequest(StrictSchema):
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)
    name: str = Field(min_length=1, max_length=120)


class CustomerLoginRequest(StrictSchema):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class CustomerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    email: str
    name: str


class CustomerMeOut(CustomerOut):
    organization_slug: str


class CustomerAuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    customer: CustomerOut
