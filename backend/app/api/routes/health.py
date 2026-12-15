from fastapi import APIRouter

router = APIRouter(tags=["health"])


@router.get("/health")
async def health_check() -> dict[str, str]:
    """Liveness/readiness probe used by Docker healthchecks and CI."""
    return {"status": "ok", "service": "reservex-backend"}
