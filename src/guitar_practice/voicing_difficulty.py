"""Relative fretting-hand effort for a single guitar voicing."""

from dataclasses import dataclass
from itertools import combinations, pairwise
from math import atan2, hypot, pi, tau

from .chords import Voicing
from .geometry import TRANSVERSE, point
from .music import Position


@dataclass(frozen=True)
class DifficultyBreakdown:
    stretch: float
    crowding: float
    coordination: float
    pressure: float
    barre_width: float = 0.0
    barre_reach: float = 0.0

    @property
    def total(self) -> float:
        return (
            self.stretch + self.crowding + self.coordination
            + self.pressure + self.barre_width + self.barre_reach
        )


def _contact(string: int, fret: int) -> tuple[float, float]:
    x, y = point(Position(string, fret), finger=True)
    return x, y / TRANSVERSE


def _finger_position_costs(fingers: dict[int, tuple[float, float]]) -> tuple[float, float, float]:
    ordered = sorted(fingers.items())
    # Nonadjacent fingers have more natural separation than adjacent ones.
    reach = max(
        (
            (hypot(x2 - x1, y2 - y1) / (28 + 10 * (second - first - 1))) ** 1.5
            for (first, (x1, y1)), (second, (x2, y2)) in combinations(ordered, 2)
        ),
        default=0.0,
    )
    coordination = 0.0
    crowding = 0.0
    angles = []
    for (first, (x1, y1)), (second, (x2, y2)) in pairwise(ordered):
        dx, dy = x2 - x1, y2 - y1
        angle = atan2(dy, dx)
        angles.append(angle)
        # Sideways spread, crowded fingertips and reaching back toward the nut all cost control.
        sideways = abs(dy) / (18 * (second - first))
        independence = 1.5 if (first, second) == (3, 4) else 1.0
        reach += independence * 0.25 * sideways
        crowding += independence * 0.30 * max(0.0, 1 - hypot(dx, dy) / 12)
        coordination += independence * 0.30 * abs(angle) / pi

    rotation = sum(min(abs(a - b), tau - abs(a - b)) / pi for a, b in pairwise(angles))
    return reach, crowding, coordination + 0.40 * rotation


def voicing_difficulty(shape: Voicing) -> float:
    """Estimate effort from fretboard geometry and finger assignments at a reference setup."""
    return difficulty_breakdown(shape).total


def difficulty_breakdown(shape: Voicing) -> DifficultyBreakdown:
    fingers: dict[int, tuple[float, float]] = {}
    pressure = 0.0
    barre_pressure = 0.0
    thumb_wrap = 0.0
    barre = shape.barre
    for stop in shape.stops:
        if not stop.fret:
            continue
        # Count each pressed string, with a modest adjustment for shorter vibrating lengths.
        # The player's string tension and action are unknown.
        load = 1 + 0.35 * (2 ** (stop.fret / 12) - 1)
        pressure += load
        if barre and barre.covers(stop):
            barre_pressure += load
        elif stop.finger == "T":
            thumb_wrap = 0.55 + 0.18 * (6 - stop.string)
        else:
            fingers[int(stop.finger)] = _contact(stop.string, stop.fret)

    stretch, crowding, coordination = _finger_position_costs(fingers)
    coordination += thumb_wrap
    pressure *= 0.42
    if barre is None:
        return DifficultyBreakdown(stretch, crowding, coordination, pressure)

    barre_x, low_y = _contact(barre.low_string, barre.fret)
    _, high_y = _contact(barre.high_string, barre.fret)
    # Measure each free finger's reach from the nearest point of the fixed barre.
    barre_reach = max(
        (hypot(x - barre_x, y - min(max(y, low_y), high_y)) for x, y in fingers.values()),
        default=0.0,
    )
    string_gaps = barre.low_string - barre.high_string
    # The span constrains the hand even where another finger frets above the barre.
    concentrated_load = 0.65 if barre.finger == "1" else 0.90
    return DifficultyBreakdown(
        stretch, crowding, coordination, pressure + concentrated_load * barre_pressure,
        barre_width=0.45 * string_gaps,
        barre_reach=0.90 * barre_reach / 28,
    )
