"""SQLite persistence for attempts, spaced reviews and application settings."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
import json
from pathlib import Path
import sqlite3
from time import time
from uuid import uuid4

from .learning import Rating, Review, reschedule
from .music import Position


@dataclass(frozen=True)
class Attempt:
    key: str
    label: str
    skill: str
    rating: Rating
    correct: bool
    seconds: float
    positions: tuple[Position, ...] = ()
    # Related skill/position observations can share one attempt group.
    counts: bool = True


SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY, value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reviews (
    tuning TEXT NOT NULL, key TEXT NOT NULL, label TEXT NOT NULL, skill TEXT NOT NULL,
    due REAL NOT NULL, interval REAL NOT NULL, attempts INTEGER NOT NULL, lapses INTEGER NOT NULL,
    PRIMARY KEY (tuning, key)
);
CREATE TABLE IF NOT EXISTS attempts (
    id INTEGER PRIMARY KEY, practice_group TEXT NOT NULL, tuning TEXT NOT NULL, key TEXT NOT NULL,
    label TEXT NOT NULL, skill TEXT NOT NULL, ts REAL NOT NULL, day TEXT NOT NULL,
    rating INTEGER NOT NULL, correct INTEGER NOT NULL, response REAL NOT NULL,
    counts INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS attempts_tuning_skill ON attempts(tuning, skill);
CREATE INDEX IF NOT EXISTS attempts_day ON attempts(day);
CREATE TABLE IF NOT EXISTS practice_time (
    practice_group TEXT PRIMARY KEY, ts REAL NOT NULL, day TEXT NOT NULL, seconds REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS attempt_positions (
    attempt_id INTEGER NOT NULL REFERENCES attempts(id) ON DELETE CASCADE,
    string INTEGER NOT NULL, fret INTEGER NOT NULL, PRIMARY KEY (attempt_id, string, fret)
);
"""


class Store:
    def __init__(self, path: str | Path):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.execute("PRAGMA journal_mode = WAL")
        self.db.executescript(SCHEMA)

    def close(self) -> None:
        self.db.close()

    def get(self, key: str, default: object = None) -> object:
        row = self.db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return default if row is None else json.loads(row["value"])

    def settings(self, values: dict[str, object]) -> None:
        with self.db:
            self.db.executemany(
                "INSERT OR REPLACE INTO settings VALUES (?,?)",
                [(key, json.dumps(value)) for key, value in values.items()],
            )

    def reviews(self, tuning: str) -> dict[str, Review]:
        rows = self.db.execute("SELECT * FROM reviews WHERE tuning=?", (tuning,))
        return {r["key"]: Review(r["due"], r["interval"], r["attempts"], r["lapses"]) for r in rows}

    def record(
        self, tuning: str, attempts: tuple[Attempt, ...], seconds: float, now: float | None = None
    ) -> None:
        if not attempts and seconds <= 0:
            return
        now = time() if now is None else now
        day = datetime.fromtimestamp(now).date().isoformat()
        group = uuid4().hex
        with self.db:
            # Acquire the write transaction before reading prior review state.
            self.db.execute(
                "INSERT INTO practice_time VALUES (?,?,?,?)", (group, now, day, max(0, seconds))
            )
            for attempt in attempts:
                row = self.db.execute(
                    "SELECT * FROM reviews WHERE tuning=? AND key=?", (tuning, attempt.key)
                ).fetchone()
                prior = (
                    None
                    if row is None
                    else Review(row["due"], row["interval"], row["attempts"], row["lapses"])
                )
                review = reschedule(prior, attempt.rating, now)
                self.db.execute(
                    "INSERT OR REPLACE INTO reviews VALUES (?,?,?,?,?,?,?,?)",
                    (
                        tuning,
                        attempt.key,
                        attempt.label,
                        attempt.skill,
                        review.due,
                        review.interval,
                        review.attempts,
                        review.lapses,
                    ),
                )
                cursor = self.db.execute(
                    "INSERT INTO attempts (practice_group,tuning,key,label,skill,ts,day,rating,correct,response,counts)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        group,
                        tuning,
                        attempt.key,
                        attempt.label,
                        attempt.skill,
                        now,
                        day,
                        attempt.rating,
                        attempt.correct,
                        max(0, attempt.seconds),
                        attempt.counts,
                    ),
                )
                self.db.executemany(
                    "INSERT INTO attempt_positions VALUES (?,?,?)",
                    [(cursor.lastrowid, p.string, p.fret) for p in set(attempt.positions)],
                )

    def due(self, tuning: str, now: float | None = None) -> list[sqlite3.Row]:
        return list(
            self.db.execute(
                "SELECT * FROM reviews WHERE tuning=? AND due<=? " "ORDER BY due",
                (tuning, time() if now is None else now),
            )
        )

    def attempts(self, tuning: str | None = None) -> list[sqlite3.Row]:
        if tuning is None:
            return list(self.db.execute("SELECT * FROM attempts WHERE counts=1 ORDER BY ts"))
        return list(
            self.db.execute("SELECT * FROM attempts WHERE counts=1 AND tuning=? ORDER BY ts", (tuning,))
        )

    def daily_time(self) -> dict[str, float]:
        return dict(
            self.db.execute("SELECT day,SUM(seconds) FROM practice_time GROUP BY day ORDER BY day")
        )

    def position_history(self, tuning: str, skill: str) -> dict[Position, list[sqlite3.Row]]:
        result: dict[Position, list[sqlite3.Row]] = defaultdict(list)
        for row in self.db.execute(
            "SELECT p.string,p.fret,a.correct,a.response,a.rating,a.ts FROM attempt_positions p "
            "JOIN attempts a ON a.id=p.attempt_id WHERE a.tuning=? AND a.skill=? ORDER BY a.ts,a.id",
            (tuning, skill),
        ):
            result[Position(row["string"], row["fret"])].append(row)
        return result

    def proficiency(self, tuning: str) -> list[sqlite3.Row]:
        return list(
            self.db.execute(
                "SELECT key,label,skill,COUNT(*) AS attempts,AVG(correct) AS accuracy,AVG(rating) AS rating "
                "FROM attempts WHERE tuning=? AND skill IN ('Chord', 'Voicing', 'Transition') "
                "GROUP BY key,skill ORDER BY skill,accuracy,label",
                (tuning,),
            )
        )
