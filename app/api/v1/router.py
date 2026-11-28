"""API v1 router."""

from fastapi import APIRouter

from app.api.v1.endpoints import (
    audit,
    auth,
    dashboard,
    health,
    jobs,
    networking,
    nodes,
    organizations,
    quotas,
    reconciliation,
    scheduler,
    storage,
    vms,
)

api_router = APIRouter()
api_router.include_router(auth.router, prefix="/auth", tags=["authentication"])
api_router.include_router(organizations.router, prefix="/organizations", tags=["organizations"])
api_router.include_router(vms.router, prefix="/vms", tags=["virtual machines"])
api_router.include_router(nodes.router, prefix="/compute-nodes", tags=["compute nodes"])
api_router.include_router(quotas.router, prefix="/quotas", tags=["quotas"])
api_router.include_router(jobs.router, prefix="/jobs", tags=["provisioning jobs"])
api_router.include_router(networking.router, prefix="/networks", tags=["networking"])
api_router.include_router(storage.router, prefix="/volumes", tags=["storage"])
api_router.include_router(audit.router, prefix="/audit-events", tags=["audit"])
api_router.include_router(reconciliation.router, prefix="/reconciliation", tags=["reconciliation"])
api_router.include_router(scheduler.router, prefix="/scheduler", tags=["scheduler"])
api_router.include_router(dashboard.router, prefix="/dashboard", tags=["dashboard"])
api_router.include_router(health.router, prefix="/health", tags=["health"])
