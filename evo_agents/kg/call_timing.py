"""Where one kg_* call spends its time in the hub's api, phase by phase, recorded inside ``timing()`` only."""

from __future__ import annotations

import math
import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

KEY = "timing_ms"


class CallTiming:
    def __init__(self, started: float | None = None, *, samples: bool = False):
        self.started = time.perf_counter() if started is None else started
        self.phases: dict[str, float] = {}
        self.samples: dict[str, list[float]] | None = {} if samples else None

    def add(self, name: str, seconds: float) -> None:
        seconds = max(seconds, 0.0)
        self.phases[name] = self.phases.get(name, 0.0) + seconds
        if self.samples is not None:
            self.samples.setdefault(name, []).append(seconds)

    def spans(self, *names: str) -> dict[str, dict[str, float | int]]:
        found = {}
        for name in names:
            seen = sorted((self.samples or {}).get(name, ()))
            if not seen:
                continue
            found[name] = {
                "calls": len(seen),
                "total_ms": round(sum(seen) * 1000, 1),
                "p50_ms": round(seen[(len(seen) - 1) // 2] * 1000, 1),
                "p95_ms": round(seen[min(len(seen) - 1, math.ceil(0.95 * len(seen)) - 1)] * 1000, 1),
            }
        return found

    def ms(self, *, total: bool = True) -> dict[str, float]:
        phases = dict(self.phases)
        if "tool" in phases:
            phases["pack"] = max(phases["tool"] - phases.get("search", 0.0) - phases.get("walk", 0.0), 0.0)
        if total:
            phases["total"] = time.perf_counter() - self.started
        return {name: round(seconds * 1000, 3) for name, seconds in phases.items()}

    def header(self, **extra: float) -> str:
        shown = {**self.ms(), **extra}
        return ", ".join(f"{name};dur={value:.3f}" for name, value in shown.items())


_current: ContextVar[CallTiming | None] = ContextVar("evo_kg_call_timing", default=None)


def current() -> CallTiming | None:
    return _current.get()


@contextmanager
def timing(started: float | None = None, *, samples: bool = False) -> Iterator[CallTiming]:
    found = CallTiming(started, samples=samples)
    token = _current.set(found)
    try:
        yield found
    finally:
        _current.reset(token)


@contextmanager
def phase(name: str) -> Iterator[None]:
    found = _current.get()
    if found is None:
        yield
        return
    began = time.perf_counter()
    try:
        yield
    finally:
        found.add(name, time.perf_counter() - began)


def attach(result: dict, found: CallTiming | None) -> dict:
    data = result.get("structuredContent") if isinstance(result, dict) else None
    if found is None or not isinstance(data, dict):
        return result
    return {**result, "structuredContent": {**data, KEY: found.ms()}}
