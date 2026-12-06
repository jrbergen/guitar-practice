"""SQLite persistence for attempts, spaced reviews and application settings."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
import json
from pathlib import Path
import sqlite3
from time import time
from uuid import uuid4

from .learning import Rating, Review, reschedule
from .music import Position


@dataclass(frozen=True)
class Profile:
    id: int
    name: str


STANDARD_PROFILE = Profile(1, "Standard")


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


SCHEMA = (
    "CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)",
    """CREATE TABLE profiles (
        id INTEGER PRIMARY KEY, name TEXT NOT NULL, name_key TEXT NOT NULL UNIQUE
    )""",
    """CREATE TABLE reviews (
        profile_id INTEGER NOT NULL REFERENCES profiles(id),
        tuning TEXT NOT NULL, key TEXT NOT NULL, label TEXT NOT NULL, skill TEXT NOT NULL,
        due REAL NOT NULL, interval REAL NOT NULL, attempts INTEGER NOT NULL, lapses INTEGER NOT NULL,
        PRIMARY KEY (profile_id, tuning, key)
    )""",
    """CREATE TABLE IF NOT EXISTS attempts (
        id INTEGER PRIMARY KEY, practice_group TEXT NOT NULL, tuning TEXT NOT NULL, key TEXT NOT NULL,
        label TEXT NOT NULL, skill TEXT NOT NULL, ts REAL NOT NULL, day TEXT NOT NULL,
        rating INTEGER NOT NULL, correct INTEGER NOT NULL, response REAL NOT NULL,
        counts INTEGER NOT NULL, profile_id INTEGER NOT NULL DEFAULT 1 REFERENCES profiles(id)
    )""",
    "CREATE INDEX attempts_profile_card ON attempts(profile_id, tuning, key)",
    "CREATE INDEX attempts_profile_day ON attempts(profile_id, day)",
    """CREATE TABLE IF NOT EXISTS practice_time (
        practice_group TEXT PRIMARY KEY, ts REAL NOT NULL, day TEXT NOT NULL, seconds REAL NOT NULL,
        profile_id INTEGER NOT NULL DEFAULT 1 REFERENCES profiles(id)
    )""",
    "CREATE INDEX practice_time_profile_day ON practice_time(profile_id, day)",
    """CREATE TABLE IF NOT EXISTS attempt_positions (
        attempt_id INTEGER NOT NULL REFERENCES attempts(id) ON DELETE CASCADE,
        string INTEGER NOT NULL, fret INTEGER NOT NULL, PRIMARY KEY (attempt_id, string, fret)
    )""",
)


class Store:
    def __init__(self, path: str | Path):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode = WAL")
        try:
            self.initialize()
            last_id = self.get("active_profile", STANDARD_PROFILE.id)
            self.active_profile = next((p for p in self.profiles() if p.id == last_id), STANDARD_PROFILE)
        except Exception:
            self.db.close()
            raise

    def initialize(self) -> None:
        # Migrate legacy rows before enabling foreign-key enforcement. The write lock
        # keeps a second process from inspecting or migrating a half-updated schema.
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            version = self.db.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                legacy = bool(self.db.execute("PRAGMA table_info(reviews)").fetchall())
                if legacy:
                    self.db.execute("ALTER TABLE reviews RENAME TO legacy_reviews")
                    for table in ("attempts", "practice_time"):
                        self.db.execute(
                            f"ALTER TABLE {table} ADD COLUMN profile_id INTEGER NOT NULL DEFAULT 1 "
                            "REFERENCES profiles(id)"
                        )
                for statement in SCHEMA:
                    self.db.execute(statement)
                self.db.execute(
                    "INSERT INTO profiles VALUES (?,?,?)",
                    (STANDARD_PROFILE.id, STANDARD_PROFILE.name, STANDARD_PROFILE.name.casefold()),
                )
                if legacy:
                    self.db.execute(
                        "INSERT INTO reviews SELECT ?, * FROM legacy_reviews", (STANDARD_PROFILE.id,)
                    )
                    self.db.execute("DROP TABLE legacy_reviews")
                    self.db.execute("DROP INDEX IF EXISTS attempts_tuning_skill")
                    self.db.execute("DROP INDEX IF EXISTS attempts_day")
                if self.db.execute("PRAGMA foreign_key_check").fetchone() is not None:
                    raise sqlite3.IntegrityError("Profile migration found data with missing references.")
                self.db.execute("PRAGMA user_version = 1")
        self.db.execute("PRAGMA foreign_keys = ON")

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

    def profiles(self) -> list[Profile]:
        rows = self.db.execute(
            "SELECT id,name FROM profiles ORDER BY id != ?, name_key", (STANDARD_PROFILE.id,)
        )
        return [Profile(row["id"], row["name"]) for row in rows]

    def create_profile(self, name: str) -> Profile:
        name = name.strip()
        if not name:
            raise ValueError("Enter a name for the new user.")
        try:
            with self.db:
                cursor = self.db.execute(
                    "INSERT INTO profiles (name,name_key) VALUES (?,?)", (name, name.casefold())
                )
                return Profile(cursor.lastrowid, name)
        except sqlite3.IntegrityError as error:
            raise ValueError("A user already has that name.") from error

    def profile(self, profile_id: int) -> Profile:
        row = self.db.execute("SELECT id,name FROM profiles WHERE id=?", (profile_id,)).fetchone()
        if row is None:
            raise ValueError("That user no longer exists.")
        return Profile(row["id"], row["name"])

    def select_profile(self, profile_id: int) -> None:
        profile = self.profile(profile_id)
        self.settings({"active_profile": profile.id})
        self.active_profile = profile

    def reviews(self, tuning: str) -> dict[str, Review]:
        rows = self.db.execute(
            "SELECT * FROM reviews WHERE profile_id=? AND tuning=?", (self.active_profile.id, tuning)
        )
        return {r["key"]: Review(r["due"], r["interval"], r["attempts"], r["lapses"]) for r in rows}

    def save_review(
        self, profile_id: int, tuning: str, key: str, label: str, skill: str, review: Review
    ) -> None:
        self.db.execute(
            """INSERT INTO reviews VALUES (?,?,?,?,?,?,?,?,?)
            ON CONFLICT (profile_id, tuning, key) DO UPDATE SET
                label=excluded.label, skill=excluded.skill, due=excluded.due,
                interval=excluded.interval, attempts=excluded.attempts, lapses=excluded.lapses""",
            (
                profile_id,
                tuning,
                key,
                label,
                skill,
                review.due,
                review.interval,
                review.attempts,
                review.lapses,
            ),
        )

    def record(
        self, tuning: str, attempts: tuple[Attempt, ...], seconds: float, now: float | None = None
    ) -> None:
        if not attempts and seconds <= 0:
            return
        now = time() if now is None else now
        day = datetime.fromtimestamp(now).date().isoformat()
        group = uuid4().hex
        profile_id = self.active_profile.id
        with self.db:
            # Acquire the write transaction before reading prior review state.
            self.db.execute(
                "INSERT INTO practice_time (practice_group,ts,day,seconds,profile_id) VALUES (?,?,?,?,?)",
                (group, now, day, max(0, seconds), profile_id),
            )
            for attempt in attempts:
                row = self.db.execute(
                    "SELECT * FROM reviews WHERE profile_id=? AND tuning=? AND key=?",
                    (profile_id, tuning, attempt.key),
                ).fetchone()
                prior = (
                    None
                    if row is None
                    else Review(row["due"], row["interval"], row["attempts"], row["lapses"])
                )
                review = reschedule(prior, attempt.rating, now)
                self.save_review(profile_id, tuning, attempt.key, attempt.label, attempt.skill, review)
                cursor = self.db.execute(
                    "INSERT INTO attempts (practice_group,tuning,key,label,skill,ts,day,rating,correct,response,counts,profile_id)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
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
                        profile_id,
                    ),
                )
                self.db.executemany(
                    "INSERT INTO attempt_positions VALUES (?,?,?)",
                    [(cursor.lastrowid, p.string, p.fret) for p in set(attempt.positions)],
                )

    def due(self, tuning: str, now: float | None = None) -> list[sqlite3.Row]:
        return list(
            self.db.execute(
                "SELECT * FROM reviews WHERE profile_id=? AND tuning=? AND due<=? ORDER BY due",
                (self.active_profile.id, tuning, time() if now is None else now),
            )
        )

    def attempts(self, tuning: str | None = None) -> list[sqlite3.Row]:
        profile_id = self.active_profile.id
        if tuning is None:
            return list(
                self.db.execute(
                    "SELECT * FROM attempts WHERE profile_id=? AND counts=1 ORDER BY ts", (profile_id,)
                )
            )
        return list(
            self.db.execute(
                "SELECT * FROM attempts WHERE profile_id=? AND counts=1 AND tuning=? ORDER BY ts",
                (profile_id, tuning),
            )
        )

    def daily_time(self) -> dict[str, float]:
        return dict(
            self.db.execute(
                "SELECT day,SUM(seconds) FROM practice_time WHERE profile_id=? GROUP BY day ORDER BY day",
                (self.active_profile.id,),
            )
        )

    def position_history(self, tuning: str, skill: str) -> dict[Position, list[sqlite3.Row]]:
        result: dict[Position, list[sqlite3.Row]] = defaultdict(list)
        for row in self.db.execute(
            "SELECT p.string,p.fret,a.correct,a.response,a.rating,a.ts FROM attempt_positions p "
            "JOIN attempts a ON a.id=p.attempt_id WHERE a.profile_id=? AND a.tuning=? AND a.skill=? ORDER BY a.ts,a.id",
            (self.active_profile.id, tuning, skill),
        ):
            result[Position(row["string"], row["fret"])].append(row)
        return result

    def proficiency(self, tuning: str) -> list[sqlite3.Row]:
        return list(
            self.db.execute(
                "SELECT key,label,skill,COUNT(*) AS attempts,AVG(correct) AS accuracy,AVG(rating) AS rating "
                "FROM attempts WHERE profile_id=? AND tuning=? AND skill IN ('Chord', 'Voicing', 'Transition') "
                "GROUP BY key,skill ORDER BY skill,accuracy,label",
                (self.active_profile.id, tuning),
            )
        )

    def reset_statistics(self, profile_id: int, *, today_only: bool) -> None:
        self.profile(profile_id)
        with self.db:
            if not today_only:
                for table in ("attempts", "practice_time", "reviews"):
                    self.db.execute(f"DELETE FROM {table} WHERE profile_id=?", (profile_id,))
                return

            today = date.today().isoformat()
            scope = (profile_id, today)
            self.db.execute("DELETE FROM practice_time WHERE profile_id=? AND day=?", scope)
            cards = self.db.execute(
                "SELECT DISTINCT tuning,key FROM attempts WHERE profile_id=? AND day=?", scope
            ).fetchall()
            self.db.execute("DELETE FROM attempts WHERE profile_id=? AND day=?", scope)
            for tuning, key in cards:
                self.rebuild_review(profile_id, tuning, key)

    def rebuild_review(self, profile_id: int, tuning: str, key: str) -> None:
        scope = (profile_id, tuning, key)
        review = None
        last = None
        for last in self.db.execute(
            "SELECT label,skill,rating,ts FROM attempts WHERE profile_id=? AND tuning=? AND key=? ORDER BY id",
            scope,
        ):
            review = reschedule(review, Rating(last["rating"]), last["ts"])
        if review is None:
            self.db.execute("DELETE FROM reviews WHERE profile_id=? AND tuning=? AND key=?", scope)
        else:
            self.save_review(profile_id, tuning, key, last["label"], last["skill"], review)
