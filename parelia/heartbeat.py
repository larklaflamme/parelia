"""
Layer 0: The Heartbeat (PARELIA_IMPL_PLAN.md §2, §6.1).

A periodic tick at frequency f₀. The pulse of existence. The root dependency —
no layer works without the tick. Uses time.monotonic() for jitter math (matches
CLOCK_MONOTONIC in the mmap struct).
"""
from __future__ import annotations

import asyncio
import math
import time

from parelia.config import TWO_PI
from parelia.vitals import CRITICAL, DIAGNOSTIC, Metric


class Heartbeat:
    def __init__(self, frequency_hz: float = 1.0, realtime: bool = True):
        self.frequency = frequency_hz
        self.period = 1.0 / frequency_hz
        self.beat_no = 0
        self.realtime = realtime          # False = simulated time (no sleep) for tests
        self._last: float | None = None
        self._last_jitter_ns = 0.0
        self.start_time = time.monotonic()
        self._sim_clock = 0.0             # advances by `period` per tick when not realtime

    async def tick(self) -> int:
        """Emit one heartbeat. Returns the beat number.

        In realtime mode it sleeps to hold cadence. In simulated mode it advances
        a virtual clock by one period — so the verification battery can run 600
        ticks in milliseconds instead of 10 minutes.
        """
        if self.realtime:
            now = time.monotonic()
            if self._last is not None:
                elapsed = now - self._last
                if elapsed < self.period:
                    await asyncio.sleep(self.period - elapsed)
            fired = time.monotonic()
            if self._last is not None:
                self._last_jitter_ns = ((fired - self._last) - self.period) * 1e9
            self._last = fired
        else:
            self._sim_clock += self.period
            self._last_jitter_ns = 0.0
        self.beat_no += 1
        return self.beat_no

    def current_phase(self) -> float:
        """Instantaneous phase [0, 2π) of the heartbeat cycle."""
        elapsed = (time.monotonic() - self.start_time) if self.realtime else self._sim_clock
        return (elapsed * TWO_PI * self.frequency) % TWO_PI

    @property
    def uptime(self) -> float:
        return (time.monotonic() - self.start_time) if self.realtime else self._sim_clock

    def vitals(self) -> dict[str, Metric]:
        return {
            "beat_number": Metric(self.beat_no, CRITICAL),
            "frequency_hz": Metric(self.frequency, CRITICAL, unit="Hz"),
            "jitter_ns": Metric(self._last_jitter_ns, CRITICAL, unit="ns"),
            "phase": Metric(self.current_phase(), DIAGNOSTIC, unit="rad"),
            "uptime_seconds": Metric(self.uptime, CRITICAL, unit="s"),
        }
