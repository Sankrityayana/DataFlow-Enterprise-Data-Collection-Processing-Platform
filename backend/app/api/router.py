from fastapi import APIRouter

from app.api import (
    audit,
    auth,
    cleaning_rules,
    datasets,
    exports,
    health,
    ingestions,
    quarantine,
    reports,
)

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(datasets.router)
api_router.include_router(ingestions.router)
api_router.include_router(audit.router)
api_router.include_router(cleaning_rules.router)
api_router.include_router(quarantine.router)
api_router.include_router(exports.router)
api_router.include_router(reports.router)
