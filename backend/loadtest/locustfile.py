"""Load test: many concurrent "users" racing for seats in one small
seat pool on a single high-demand event.

Each simulated user repeatedly: picks a random seat from a small,
shared pool, tries to reserve it (`POST /reservations`), and -- if the
reservation wins -- immediately checks it out (`POST
/bookings/checkout`). A 409 at either step is the *expected* signal
that someone else got there first (see docs/roadmap.md Phase 6 / the
Phase 3 concurrency tests); it's recorded as a "conflict", not a
failure, and only a genuinely unexpected status code fails the request.

Setup (seat pool + demo users) is done once by `scripts/seed.py`
beforehand; this file is pointed at the resulting event/seat/user ids
via environment variables (see `run_loadtest.sh`).
"""
import os
import random
import uuid

from locust import HttpUser, between, events, task

EVENT_ID = os.environ["LOADTEST_EVENT_ID"]
SEAT_IDS = os.environ["LOADTEST_SEAT_IDS"].split(",")
USER_IDS = os.environ["LOADTEST_USER_IDS"].split(",")

counters = {"bookings": 0, "reservation_conflicts": 0, "checkout_conflicts": 0}


@events.quitting.add_listener
def _print_custom_counters(environment, **kwargs):
    print(
        "\n--- custom counters ---\n"
        f"successful_bookings={counters['bookings']}\n"
        f"reservation_conflicts={counters['reservation_conflicts']}\n"
        f"checkout_conflicts={counters['checkout_conflicts']}\n"
    )


class SeatBookingUser(HttpUser):
    # Near-zero think time: we *want* many requests racing for the same
    # handful of seats in a short window, not a realistic browsing pace.
    wait_time = between(0.01, 0.05)

    @task
    def reserve_and_checkout_a_seat(self):
        seat_id = random.choice(SEAT_IDS)
        user_id = random.choice(USER_IDS)

        with self.client.post(
            "/reservations",
            json={"event_id": EVENT_ID, "user_id": user_id, "seat_ids": [seat_id]},
            name="POST /reservations",
            catch_response=True,
        ) as reserve_resp:
            if reserve_resp.status_code == 201:
                reserve_resp.success()
                reservation = reserve_resp.json()
            elif reserve_resp.status_code == 409:
                # Expected: another virtual user already holds/booked this seat.
                reserve_resp.success()
                counters["reservation_conflicts"] += 1
                return
            else:
                reserve_resp.failure(f"unexpected status {reserve_resp.status_code}: {reserve_resp.text}")
                return

        with self.client.post(
            "/bookings/checkout",
            json={
                "reservation_id": reservation["id"],
                "user_id": user_id,
                "idempotency_key": str(uuid.uuid4()),
            },
            name="POST /bookings/checkout",
            catch_response=True,
        ) as checkout_resp:
            if checkout_resp.status_code == 201:
                checkout_resp.success()
                counters["bookings"] += 1
            elif checkout_resp.status_code == 409:
                # Expected under concurrent extend/cancel/expiry races.
                checkout_resp.success()
                counters["checkout_conflicts"] += 1
            else:
                checkout_resp.failure(
                    f"unexpected status {checkout_resp.status_code}: {checkout_resp.text}"
                )
