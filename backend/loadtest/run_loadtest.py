"""Orchestrates the Phase 6 load test: seeds fresh data, runs Locust
headless at a few concurrency levels against the small seat pool, runs
the hard double-booking correctness check after each run, and writes
real numbers (no fabricated figures) to RESULTS.md.

Usage (from backend/, with the app + a real Postgres/Redis already
running, per docs/roadmap.md):
    python -m loadtest.run_loadtest
"""
import csv
import io
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import psycopg

HERE = Path(__file__).parent
BACKEND_HOST = os.environ.get("LOADTEST_HOST", "http://localhost:8000/api/v1")
SYNC_DATABASE_URL = os.environ["SYNC_DATABASE_URL"].replace("+psycopg", "")

# (concurrent users, spawn_rate, duration_seconds)
RUNS = [
    (10, 10, "15s"),
    (50, 25, "20s"),
    (100, 50, "20s"),
]


def seed() -> dict:
    result = subprocess.run(
        [sys.executable, "-m", "scripts.seed"],
        cwd=HERE.parent,
        capture_output=True,
        text=True,
        env=os.environ,
        check=True,
    )
    out = result.stdout
    event_id = re.search(r"event_id=(\S+)", out).group(1)
    user_ids = re.search(r"user_ids=\[(.*?)\]", out).group(1)
    seat_ids = re.search(r"seat_ids=\[(.*?)\]", out).group(1)
    clean = lambda s: [x.strip().strip("'") for x in s.split(",") if x.strip()]
    return {
        "event_id": event_id,
        "user_ids": clean(user_ids),
        "seat_ids": clean(seat_ids),
    }


def run_locust(users: int, spawn_rate: int, duration: str, csv_prefix: Path) -> str:
    env = os.environ.copy()
    cmd = [
        sys.executable,
        "-m",
        "locust",
        "-f",
        str(HERE / "locustfile.py"),
        "--headless",
        "--host",
        BACKEND_HOST,
        "-u",
        str(users),
        "-r",
        str(spawn_rate),
        "-t",
        duration,
        "--csv",
        str(csv_prefix),
        "--csv-full-history",
    ]
    result = subprocess.run(cmd, cwd=HERE, capture_output=True, text=True, env=env)
    return result.stdout + result.stderr


def parse_stats_csv(csv_prefix: Path) -> list[dict]:
    stats_file = Path(f"{csv_prefix}_stats.csv")
    with stats_file.open() as f:
        return list(csv.DictReader(f))


def correctness_check() -> tuple[int, list]:
    with psycopg.connect(SYNC_DATABASE_URL) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT seat_id, COUNT(*) FROM booking_seats "
                "GROUP BY seat_id HAVING COUNT(*) > 1"
            )
            rows = cur.fetchall()
            cur.execute("SELECT COUNT(*) FROM booking_seats")
            total = cur.fetchone()[0]
    return total, rows


def main() -> None:
    results_dir = HERE / "results"
    results_dir.mkdir(exist_ok=True)

    report = io.StringIO()
    report.write("# Phase 6 — Load test results\n\n")
    report.write(
        "Real `locust` runs against the live FastAPI app "
        "(`uvicorn app.main:app`), a local PostgreSQL 16 instance, and "
        "a local Redis instance — not simulated/estimated numbers.\n\n"
        "Each run seeds a fresh event with a 20-seat pool "
        "(`backend/scripts/seed.py`: rows A/B, 10 seats each) and 3 demo "
        "users, then points every virtual user at that same small pool "
        "so they genuinely race for seats.\n\n"
    )

    for users, spawn_rate, duration in RUNS:
        print(f"=== seeding for {users}-user run ===")
        seeded = seed()
        os.environ["LOADTEST_EVENT_ID"] = seeded["event_id"]
        os.environ["LOADTEST_SEAT_IDS"] = ",".join(seeded["seat_ids"])
        os.environ["LOADTEST_USER_IDS"] = ",".join(seeded["user_ids"])

        print(f"=== running locust: {users} users, spawn rate {spawn_rate}, {duration} ===")
        csv_prefix = results_dir / f"run_{users}users"
        output = run_locust(users, spawn_rate, duration, csv_prefix)
        print(output[-3000:])

        stats = parse_stats_csv(csv_prefix)
        counters_match = re.search(
            r"successful_bookings=(\d+)\nreservation_conflicts=(\d+)\ncheckout_conflicts=(\d+)",
            output,
        )
        bookings, reservation_conflicts, checkout_conflicts = (
            counters_match.groups() if counters_match else ("?", "?", "?")
        )

        total_dupes, dupe_rows = correctness_check()

        report.write(f"## Run: {users} concurrent users (spawn rate {spawn_rate}/s, {duration})\n\n")
        report.write(f"- Seat pool: 20 seats (event `{seeded['event_id']}`)\n")
        report.write(f"- Successful bookings (this run's counter): {bookings}\n")
        report.write(f"- Reservation conflicts (409 on `POST /reservations`): {reservation_conflicts}\n")
        report.write(f"- Checkout conflicts (409 on `POST /bookings/checkout`): {checkout_conflicts}\n\n")
        report.write("| Endpoint | Requests | Failures | p50 (ms) | p95 (ms) | p99 (ms) |\n")
        report.write("|---|---|---|---|---|---|\n")
        for row in stats:
            if row["Name"] == "Aggregated":
                continue
            report.write(
                f"| {row['Name']} | {row['Request Count']} | {row['Failure Count']} | "
                f"{row['50%']} | {row['95%']} | {row['99%']} |\n"
            )
        agg = next((r for r in stats if r["Name"] == "Aggregated"), None)
        if agg:
            report.write(
                f"| **Aggregated** | {agg['Request Count']} | {agg['Failure Count']} | "
                f"{agg['50%']} | {agg['95%']} | {agg['99%']} |\n"
            )
        report.write(
            f"\n**Correctness check** "
            f"(`SELECT seat_id, COUNT(*) FROM booking_seats GROUP BY seat_id HAVING COUNT(*) > 1`, "
            f"across all {total_dupes} booking_seats rows in the DB at this point): "
            f"**{len(dupe_rows)} seats double-booked**"
            f"{' -- FAIL' if dupe_rows else ' -- zero rows, as required.'}\n\n"
        )

        time.sleep(1)

    (HERE / "RESULTS.md").write_text(report.getvalue())
    print(f"\nWrote {HERE / 'RESULTS.md'}")


if __name__ == "__main__":
    main()
