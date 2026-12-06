"""Rating-based spaced repetition and interleaving."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from enum import IntEnum
from random import Random
from typing import Mapping, Sequence, TypeVar

DAY = 86400
T = TypeVar("T")


class Rating(IntEnum):
    AGAIN = 1
    HARD = 2
    GOOD = 3
    EASY = 4


@dataclass(frozen=True)
class Review:
    due: float
    interval: float = 0
    attempts: int = 0
    lapses: int = 0


def reschedule(prior: Review | None, rating: Rating, now: float) -> Review:
    old = prior or Review(now)
    if rating == Rating.AGAIN:
        interval = 600 / DAY
    elif rating == Rating.HARD:
        interval = min(180.0, max(1.0, old.interval * 1.2))
    elif rating == Rating.GOOD:
        interval = min(180.0, max(1.0, old.interval * 2.2))
    else:
        interval = min(180.0, max(3.0, old.interval * 3.2))
    return Review(
        now + interval * DAY, interval, old.attempts + 1, old.lapses + (rating == Rating.AGAIN)
    )


def select(
    items: Sequence[tuple[str, T]],
    size: int,
    mode: str,
    reviews: Mapping[str, Review],
    now: float,
    rng: Random,
) -> list[T]:
    if not items:
        return []
    if mode == "Sequential":
        ordered = [item for _, item in items]
    else:
        shuffled = list(items)
        rng.shuffle(shuffled)
        if mode == "Random":
            ordered = [item for _, item in shuffled]
        else:
            due = deque(
                sorted(
                    (
                        (key, item)
                        for key, item in shuffled
                        if key in reviews and reviews[key].due <= now
                    ),
                    key=lambda pair: (reviews[pair[0]].due, -reviews[pair[0]].lapses),
                )
            )
            new = deque((key, item) for key, item in shuffled if key not in reviews)
            later = deque(
                sorted(
                    ((key, item) for key, item in shuffled if key in reviews and reviews[key].due > now),
                    key=lambda pair: reviews[pair[0]].due,
                )
            )
            ordered = []
            while due or new or later:
                for lane in (due, new, later, due, new):
                    if lane:
                        ordered.append(lane.popleft()[1])
    repeats, remainder = divmod(size, len(ordered))
    return ordered * repeats + ordered[:remainder]
