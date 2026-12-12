"""Form autofill profile management and suggestion endpoints.

Mounted under ``/organizations/{org_id}``. Admins manage per-domain profiles;
agents can request suggestions. Suggestions are deterministic and tenant-scoped:
the route never returns data from another organization and never stores the
values a user typed into the external form.
"""

from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import OrgContext, OrgRole, require_org_membership
from app.core.exceptions import AppError
from app.core.rate_limit import rate_limit
from app.db.session import get_db_session
from app.models.audit_log import ActorType
from app.models.form_profile import FormProfile
from app.schemas.form_autofill import (
    AutofillSuggestRequest,
    AutofillSuggestResponse,
    FormProfileCreate,
    FormProfileOut,
    FormProfileUpdate,
)
from app.services.audit_service import AuditService
from app.services.form_autofill_service import FormAutofillService

router = APIRouter(prefix="/organizations/{org_id}", tags=["form-autofill"])

# Suggestion requests are cheap but user-triggered; cap bursts per client.
_suggest_rate_limit = rate_limit("autofill:suggest", limit=60, window_seconds=60)


async def _require_profile(
    *, db: AsyncSession, organization_id: UUID, profile_id: UUID
) -> FormProfile:
    profile = await FormAutofillService(db).get_profile(
        organization_id=organization_id, profile_id=profile_id
    )
    if profile is None:
        raise AppError(
            code="FORM_PROFILE_NOT_FOUND",
            message="Form profile not found.",
            status_code=404,
        )
    return profile


@router.get("/form-profiles", response_model=list[FormProfileOut])
async def list_form_profiles(
    ctx: OrgContext = Depends(require_org_membership(OrgRole.VIEWER)),
    db: AsyncSession = Depends(get_db_session),
) -> list[FormProfileOut]:
    """List every form profile owned by this organization."""
    profiles = await FormAutofillService(db).list_profiles(ctx.organization.id)
    return [FormProfileOut.model_validate(profile) for profile in profiles]


@router.post(
    "/form-profiles",
    response_model=FormProfileOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_form_profile(
    body: FormProfileCreate,
    ctx: OrgContext = Depends(require_org_membership(OrgRole.ADMIN)),
    db: AsyncSession = Depends(get_db_session),
) -> FormProfileOut:
    """Create the field-mapping profile for an external domain."""
    profile = await FormAutofillService(db).create_profile(
        organization_id=ctx.organization.id,
        created_by=ctx.user.id,
        payload=body,
    )
    await AuditService(db).record(
        organization_id=ctx.organization.id,
        actor_type=ActorType.USER,
        actor_id=ctx.user.id,
        action="form_profile.created",
        resource_type="form_profile",
        resource_id=profile.id,
        details={"domain": profile.domain, "mappings": len(profile.field_mappings or {})},
    )
    await db.commit()
    return FormProfileOut.model_validate(profile)


@router.get("/form-profiles/{profile_id}", response_model=FormProfileOut)
async def get_form_profile(
    profile_id: UUID,
    ctx: OrgContext = Depends(require_org_membership(OrgRole.VIEWER)),
    db: AsyncSession = Depends(get_db_session),
) -> FormProfileOut:
    """Get one form profile."""
    profile = await _require_profile(
        db=db, organization_id=ctx.organization.id, profile_id=profile_id
    )
    return FormProfileOut.model_validate(profile)


@router.patch("/form-profiles/{profile_id}", response_model=FormProfileOut)
async def update_form_profile(
    profile_id: UUID,
    body: FormProfileUpdate,
    ctx: OrgContext = Depends(require_org_membership(OrgRole.ADMIN)),
    db: AsyncSession = Depends(get_db_session),
) -> FormProfileOut:
    """Update mappings, the display name, or the active flag."""
    profile = await _require_profile(
        db=db, organization_id=ctx.organization.id, profile_id=profile_id
    )
    updated = await FormAutofillService(db).update_profile(profile=profile, payload=body)
    await AuditService(db).record(
        organization_id=ctx.organization.id,
        actor_type=ActorType.USER,
        actor_id=ctx.user.id,
        action="form_profile.updated",
        resource_type="form_profile",
        resource_id=updated.id,
        details={"domain": updated.domain, "is_active": updated.is_active},
    )
    await db.commit()
    return FormProfileOut.model_validate(updated)


@router.delete("/form-profiles/{profile_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_form_profile(
    profile_id: UUID,
    ctx: OrgContext = Depends(require_org_membership(OrgRole.ADMIN)),
    db: AsyncSession = Depends(get_db_session),
) -> None:
    """Delete a form profile."""
    profile = await _require_profile(
        db=db, organization_id=ctx.organization.id, profile_id=profile_id
    )
    domain = profile.domain
    await FormAutofillService(db).delete_profile(profile=profile)
    await AuditService(db).record(
        organization_id=ctx.organization.id,
        actor_type=ActorType.USER,
        actor_id=ctx.user.id,
        action="form_profile.deleted",
        resource_type="form_profile",
        resource_id=profile_id,
        details={"domain": domain},
    )
    await db.commit()


@router.post(
    "/autofill/suggest",
    response_model=AutofillSuggestResponse,
    dependencies=[Depends(_suggest_rate_limit)],
)
async def suggest_autofill(
    body: AutofillSuggestRequest,
    ctx: OrgContext = Depends(require_org_membership(OrgRole.AGENT)),
    db: AsyncSession = Depends(get_db_session),
) -> AutofillSuggestResponse:
    """Return suggested values for an observed external form."""
    result = await FormAutofillService(db).suggest(
        organization_id=ctx.organization.id,
        agent=ctx.user,
        payload=body,
    )
    # Audit counts only: never persist the suggested values or the page contents.
    await AuditService(db).record(
        organization_id=ctx.organization.id,
        actor_type=ActorType.USER,
        actor_id=ctx.user.id,
        action="autofill.suggested",
        resource_type="form_profile",
        resource_id=result.profile_id,
        details={
            "domain": body.domain[:255],
            "field_count": len(body.fields),
            "suggestion_count": len(result.suggestions),
        },
    )
    await db.commit()
    return result
