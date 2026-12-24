"""Minimal read-only users listing.

Auth/JWT is explicitly deferred (see docs/roadmap.md Phase 5 /
docs/architecture.md); the frontend uses a plain user_id selector
backed by this endpoint instead of a real login flow.
"""
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.models.user import User
from app.schemas.user import UserRead

router = APIRouter(prefix="/users", tags=["users"])


@router.get("", response_model=list[UserRead])
async def list_users(db: AsyncSession = Depends(get_db)) -> list[User]:
    result = await db.execute(select(User).order_by(User.created_at))
    return list(result.scalars().all())
