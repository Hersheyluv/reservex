"""Shared test fixtures.

Tests run against a real local PostgreSQL 16 instance (reservex_test
database), not SQLite -- see tests/README.md for why: the concurrency
tests specifically exercise `SELECT ... FOR UPDATE` / `SKIP LOCKED`
row-locking semantics across independent connections, which SQLite
cannot reproduce faithfully (it serializes all writes at the file level
regardless of application-level locking statements).
"""
import os
import subprocess
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.models.event import Event
from app.models.seat import Seat, SeatStatus
from app.models.user import User
from app.models.venue import SeatSection, Venue

TEST_DATABASE_URL = "postgresql+asyncpg://reservex:reservex@localhost:5432/reservex_test"
TEST_SYNC_DATABASE_URL = "postgresql+psycopg://reservex:reservex@localhost:5432/reservex_test"
BACKEND_DIR = Path(__file__).resolve().parent.parent


def _run_migrations():
    """Reset reservex_test to a clean schema by running the real Alembic
    migrations against it (not Base.metadata.create_all), so enum types
    etc. created only by the migration exist -- tests exercise the exact
    schema that ships, not an ORM-reconstructed approximation of it."""
    env = {**os.environ, "SYNC_DATABASE_URL": TEST_SYNC_DATABASE_URL}
    subprocess.run(
        ["python3", "-m", "alembic", "downgrade", "base"],
        cwd=BACKEND_DIR,
        env=env,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["python3", "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND_DIR,
        env=env,
        check=True,
        capture_output=True,
    )


@pytest.fixture(scope="session", autouse=True)
def _migrate_once():
    _run_migrations()


@pytest_asyncio.fixture
async def engine():
    """A fresh engine per test function, bound to that test's event loop
    (pytest-asyncio's default loop scope is function-scoped)."""
    eng = create_async_engine(TEST_DATABASE_URL, pool_size=20, max_overflow=20)
    yield eng
    await eng.dispose()


@pytest_asyncio.fixture
async def session_factory(engine):
    """A sessionmaker bound to the real test engine. Each call site opens
    its own independent AsyncSession (and therefore its own Postgres
    backend connection), which is what the concurrency tests need."""
    return async_sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)


@pytest_asyncio.fixture
async def db(session_factory) -> AsyncSession:
    async with session_factory() as session:
        yield session


@pytest_asyncio.fixture(autouse=True)
async def _clean_tables(engine):
    yield
    async with engine.begin() as conn:
        for table in (
            "payment_simulations",
            "booking_seats",
            "bookings",
            "seats",
            "reservations",
            "events",
            "seat_sections",
            "venues",
            "users",
        ):
            await conn.execute(text(f"TRUNCATE TABLE {table} CASCADE"))


@pytest_asyncio.fixture
async def seeded_event(db: AsyncSession):
    """Creates a venue/section/event/user and `num_seats` AVAILABLE seats,
    returns (event_id, user_id, [seat_ids])."""

    async def _make(num_seats: int = 4):
        async with db.begin():
            venue = Venue(name="Test Arena", city="Test City", address="1 Test Ave")
            db.add(venue)
            await db.flush()

            section = SeatSection(venue_id=venue.id, name="GA", display_order=0)
            db.add(section)
            await db.flush()

            now = datetime.now(UTC)
            event = Event(
                venue_id=venue.id,
                name="Test Event",
                description="",
                starts_at=now + timedelta(days=1),
                ends_at=now + timedelta(days=1, hours=2),
            )
            db.add(event)
            await db.flush()

            user = User(
                email=f"user-{uuid.uuid4().hex[:8]}@test.local",
                hashed_password="x",
                full_name="Test User",
            )
            db.add(user)
            await db.flush()

            seats = [
                Seat(
                    event_id=event.id,
                    section_id=section.id,
                    row_label="A",
                    seat_number=i,
                    price_cents=1000,
                    status=SeatStatus.AVAILABLE,
                )
                for i in range(1, num_seats + 1)
            ]
            db.add_all(seats)
            await db.flush()

            event_id, user_id = event.id, user.id
            seat_ids = [s.id for s in seats]

        return event_id, user_id, seat_ids

    return _make
