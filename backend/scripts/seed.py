"""Seed a sample venue + event + small seat map for manual testing.

Usage (from backend/):
    python -m scripts.seed

Idempotent-ish: re-running creates a new event each time (timestamped
name) rather than erroring on unique constraints, so it's safe to use
repeatedly against a dev database.
"""
import asyncio
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.db.session import AsyncSessionLocal
from app.models.event import Event
from app.models.seat import Seat, SeatStatus
from app.models.user import User
from app.models.venue import SeatSection, Venue

SEAT_ROWS = ["A", "B"]
SEATS_PER_ROW = 10
PRICE_CENTS = 5_000


async def seed() -> None:
    async with AsyncSessionLocal() as db:
        async with db.begin():
            existing_venue = (
                await db.execute(select(Venue).where(Venue.name == "ReserveX Demo Arena"))
            ).scalar_one_or_none()
            if existing_venue is not None:
                venue = existing_venue
                section = (
                    await db.execute(
                        select(SeatSection).where(SeatSection.venue_id == venue.id)
                    )
                ).scalars().first()
            else:
                venue = Venue(
                    name="ReserveX Demo Arena",
                    city="Hyderabad",
                    address="1 Demo Street",
                )
                db.add(venue)
                await db.flush()

                section = SeatSection(venue_id=venue.id, name="General", display_order=0)
                db.add(section)
                await db.flush()

            now = datetime.now(UTC)
            event = Event(
                venue_id=venue.id,
                name=f"Demo Concert {now.isoformat(timespec='seconds')}",
                description="Seed data for manual/local testing of booking concurrency.",
                starts_at=now + timedelta(days=7),
                ends_at=now + timedelta(days=7, hours=3),
            )
            db.add(event)
            await db.flush()

            seats = []
            for row in SEAT_ROWS:
                for number in range(1, SEATS_PER_ROW + 1):
                    seats.append(
                        Seat(
                            id=uuid.uuid4(),
                            event_id=event.id,
                            section_id=section.id,
                            row_label=row,
                            seat_number=number,
                            price_cents=PRICE_CENTS,
                            status=SeatStatus.AVAILABLE,
                        )
                    )
            db.add_all(seats)

            demo_users = []
            for email, full_name in [
                ("demo@reservex.test", "Demo User"),
                ("alex@reservex.test", "Alex Rivera"),
                ("priya@reservex.test", "Priya Nair"),
            ]:
                user = (
                    await db.execute(select(User).where(User.email == email))
                ).scalar_one_or_none()
                if user is None:
                    user = User(
                        email=email,
                        hashed_password="not-a-real-hash",
                        full_name=full_name,
                    )
                    db.add(user)
                    await db.flush()
                demo_users.append(user)
            demo_user = demo_users[0]

        print(f"venue_id={venue.id}")
        print(f"event_id={event.id}")
        print(f"user_id={demo_user.id}")
        print(f"user_ids={[str(u.id) for u in demo_users]}")
        print(f"seat_ids={[str(s.id) for s in seats]}")


if __name__ == "__main__":
    asyncio.run(seed())
