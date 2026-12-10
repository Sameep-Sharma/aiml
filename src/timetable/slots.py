"""Canonical daytime slot definitions."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Slot:
    day: str
    period: str
    start: str
    end: str


DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday")
PERIODS = {
    "P1": ("08:00", "09:00"),
    "P2": ("09:00", "10:00"),
    "P3": ("10:30", "11:30"),
    "P4": ("11:30", "12:30"),
    "P5": ("14:00", "15:00"),
    "P6": ("15:00", "16:00"),
    "P7": ("16:00", "17:00"),
}


def daytime_slots() -> tuple[Slot, ...]:
    """Return the 39 valid daytime slots in display order."""
    slots: list[Slot] = []
    for day in DAYS:
        period_names = ("P1", "P2", "P3", "P4") if day == "Saturday" else tuple(PERIODS)
        for period in period_names:
            start, end = PERIODS[period]
            slots.append(Slot(day, period, start, end))
    return tuple(slots)


def valid_block_starts(duration_periods: int) -> tuple[str, ...]:
    """Return valid period starts for a consecutive block."""
    if duration_periods == 1:
        return tuple(PERIODS)
    if duration_periods == 2:
        return ("P1", "P3", "P5", "P6")
    if duration_periods == 3:
        return ("P5",)
    raise ValueError("duration_periods must be 1, 2, or 3")
