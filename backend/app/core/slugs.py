import re
import secrets

from app.repositories.organization_repository import OrganizationRepository

_SLUG_CLEAN_RE = re.compile(r"[^a-z0-9]+")


def slugify(value: str) -> str:
    """Convert arbitrary organization text into a URL-safe slug."""
    cleaned = _SLUG_CLEAN_RE.sub("-", value.strip().lower()).strip("-")
    return cleaned[:64] or "org"


async def generate_unique_org_slug(
    repo: OrganizationRepository,
    *,
    preferred: str,
) -> str:
    """Return a unique slug using preferred text with collision-safe random suffix."""
    base = slugify(preferred)
    candidate = base
    while await repo.slug_exists(candidate):
        suffix = secrets.token_hex(3)
        candidate = f"{base[:72]}-{suffix}"
    return candidate
