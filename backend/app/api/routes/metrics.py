"""Minimal `/metrics`-style endpoint (see app.core.metrics).

Returns the current in-process counters as JSON, notably
`reservation_create.success` / `.conflict` and `checkout.success` /
`.conflict` -- the booking success/conflict rates called for in
docs/roadmap.md Phase 7. Counters reset on process restart; this is a
dev/demo-grade stand-in for a real metrics backend (Prometheus, etc.),
not a production one.
"""
from fastapi import APIRouter

from app.core.metrics import snapshot

router = APIRouter(tags=["metrics"])


@router.get("/metrics")
async def get_metrics() -> dict[str, int]:
    return snapshot()
