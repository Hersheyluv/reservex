"""Minimal in-process counters for the `/metrics` endpoint.

Deliberately not a full Prometheus client: Phase 7 is explicitly the
first thing to drop if short on time (see docs/roadmap.md), so this is
the smallest thing that actually works -- a thread-safe counter map,
exposed as JSON. Swapping it for `prometheus_client` later would only
touch this file and the metrics route.
"""
import threading

_lock = threading.Lock()
_counters: dict[str, int] = {}


def increment(name: str, amount: int = 1) -> None:
    with _lock:
        _counters[name] = _counters.get(name, 0) + amount


def snapshot() -> dict[str, int]:
    with _lock:
        return dict(_counters)
