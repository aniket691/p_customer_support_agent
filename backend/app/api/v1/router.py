from fastapi import APIRouter

from app.api.v1 import tools
from app.api.v1.admin import router as admin_router
from app.api.v1.approvals import router as approvals_router
from app.api.v1.auth import router as auth_router
from app.api.v1.conversations import admin_router as admin_conversations_router
from app.api.v1.conversations import portal_router as portal_conversations_router
from app.api.v1.form_autofill import router as form_autofill_router
from app.api.v1.health import router as health_router
from app.api.v1.knowledge import router as knowledge_router
from app.api.v1.organizations import router as organizations_router
from app.api.v1.support import router as support_router
from app.api.v1.voice import portal_voice_router, support_voice_router

api_v1_router = APIRouter()
api_v1_router.include_router(health_router)
api_v1_router.include_router(auth_router)
api_v1_router.include_router(organizations_router)
api_v1_router.include_router(portal_conversations_router)
api_v1_router.include_router(admin_conversations_router)
api_v1_router.include_router(knowledge_router)
api_v1_router.include_router(tools.router)
api_v1_router.include_router(admin_router, prefix="/organizations", tags=["analytics"])
api_v1_router.include_router(approvals_router, prefix="/organizations", tags=["approvals"])
api_v1_router.include_router(form_autofill_router)
api_v1_router.include_router(support_router)
api_v1_router.include_router(support_voice_router)
api_v1_router.include_router(portal_voice_router)
# api_v1_router.include_router(admin_router, prefix="/admin", tags=["admin"])
