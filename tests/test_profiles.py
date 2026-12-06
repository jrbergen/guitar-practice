import sqlite3
from datetime import date, datetime, time, timedelta

import pytest

from guitar_practice.learning import Rating, reschedule
from guitar_practice.music import Position
from guitar_practice.store import STANDARD_PROFILE, Attempt, Store


def test_legacy_statistics_migrate_to_standard(tmp_path):
    path = tmp_path / "legacy.sqlite3"
    with sqlite3.connect(path) as old:
        old.executescript("""
            CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            INSERT INTO settings VALUES ('theme', '"Light"');
            CREATE TABLE reviews (
                tuning TEXT NOT NULL, key TEXT NOT NULL, label TEXT NOT NULL, skill TEXT NOT NULL,
                due REAL NOT NULL, interval REAL NOT NULL, attempts INTEGER NOT NULL, lapses INTEGER NOT NULL,
                PRIMARY KEY (tuning, key)
            );
            INSERT INTO reviews VALUES ('standard', 'E', 'E major', 'Chord', 2000, 1, 1, 0);
            CREATE TABLE attempts (
                id INTEGER PRIMARY KEY, practice_group TEXT NOT NULL, tuning TEXT NOT NULL, key TEXT NOT NULL,
                label TEXT NOT NULL, skill TEXT NOT NULL, ts REAL NOT NULL, day TEXT NOT NULL,
                rating INTEGER NOT NULL, correct INTEGER NOT NULL, response REAL NOT NULL,
                counts INTEGER NOT NULL
            );
            CREATE INDEX attempts_day ON attempts(day);
            CREATE INDEX attempts_tuning_skill ON attempts(tuning, skill);
            INSERT INTO attempts VALUES (37, 'group', 'standard', 'E', 'E major', 'Chord',
                                         1000, '1970-01-01', 3, 1, 2, 1);
            CREATE TABLE practice_time (
                practice_group TEXT PRIMARY KEY, ts REAL NOT NULL, day TEXT NOT NULL, seconds REAL NOT NULL
            );
            INSERT INTO practice_time VALUES ('group', 1000, '1970-01-01', 10);
            CREATE TABLE attempt_positions (
                attempt_id INTEGER NOT NULL REFERENCES attempts(id) ON DELETE CASCADE,
                string INTEGER NOT NULL, fret INTEGER NOT NULL, PRIMARY KEY (attempt_id, string, fret)
            );
            INSERT INTO attempt_positions VALUES (37, 6, 0);
        """)

    store = Store(path)
    assert store.profiles() == [STANDARD_PROFILE]
    assert store.active_profile == STANDARD_PROFILE
    assert store.get("theme") == "Light"
    assert store.attempts()[0]["id"] == 37
    assert store.daily_time() == {"1970-01-01": 10}
    assert store.reviews("standard")["E"].due == 2000
    assert store.position_history("standard", "Chord")[Position(6, 0)][0]["correct"]
    assert store.db.execute("PRAGMA foreign_key_check").fetchall() == []
    alex = store.create_profile("Alex")
    store.select_profile(alex.id)
    assert store.attempts() == []
    assert store.daily_time() == {}
    assert store.reviews("standard") == {}
    store.close()

    store = Store(path)
    assert store.active_profile == alex
    store.select_profile(STANDARD_PROFILE.id)
    assert store.attempts()[0]["id"] == 37
    store.close()


def test_statistics_and_review_schedule_are_isolated_by_user(tmp_path):
    store = Store(tmp_path / "practice.sqlite3")
    pos = Position(6, 1)
    standard_attempt = Attempt("E", "E major", "Chord", Rating.AGAIN, False, 8, (pos,))
    alex_attempt = Attempt("E", "E major", "Chord", Rating.EASY, True, 2, (pos,))
    store.record("standard", (standard_attempt,), 12, now=1000)
    alex = store.create_profile(" Alex ")
    assert alex.name == "Alex"
    with pytest.raises(ValueError, match="already"):
        store.create_profile("alex")
    with pytest.raises(ValueError, match="Enter"):
        store.create_profile(" ")
    store.select_profile(alex.id)
    assert store.due("standard", now=999999) == []
    store.record("standard", (alex_attempt,), 5, now=1000)
    assert store.reviews("standard")["E"] == reschedule(None, Rating.EASY, 1000)
    assert store.position_history("standard", "Chord")[pos][0]["response"] == 2
    assert [(row["attempts"], row["accuracy"]) for row in store.proficiency("standard")] == [(1, 1.0)]
    assert len(store.attempts("standard")) == 1
    assert sum(store.daily_time().values()) == 5

    store.select_profile(STANDARD_PROFILE.id)
    assert store.reviews("standard")["E"] == reschedule(None, Rating.AGAIN, 1000)
    assert len(store.due("standard", now=1600)) == 1
    assert store.position_history("standard", "Chord")[pos][0]["response"] == 8
    assert sum(store.daily_time().values()) == 12
    store.close()


def test_reset_today_rebuilds_only_that_users_affected_reviews(tmp_path):
    store = Store(tmp_path / "practice.sqlite3")
    today = date.today()
    yesterday = today - timedelta(days=1)
    previous = datetime.combine(yesterday, time(12)).timestamp()
    current = datetime.combine(today, time(12)).timestamp()
    pos = Position(5, 2)
    earlier = Attempt("E", "E major", "Chord", Rating.GOOD, True, 3, (pos,))
    later = Attempt("E", "E major", "Chord", Rating.AGAIN, False, 5, (pos,))
    new = Attempt("F", "F major", "Chord", Rating.EASY, True, 1, (Position(6, 1),))
    store.record("standard", (earlier,), 10, now=previous)
    store.record("standard", (later, new), 12, now=current)
    store.record("standard", (), 4, now=current)
    alex = store.create_profile("Alex")
    store.select_profile(alex.id)
    store.record("standard", (new,), 5, now=current)

    store.reset_statistics(STANDARD_PROFILE.id, today_only=True)
    assert store.active_profile == alex
    assert store.daily_time() == {today.isoformat(): 5}
    assert len(store.attempts()) == 1
    store.select_profile(STANDARD_PROFILE.id)
    assert store.daily_time() == {yesterday.isoformat(): 10}
    assert store.reviews("standard") == {"E": reschedule(None, Rating.GOOD, previous)}
    assert len(store.position_history("standard", "Chord")[pos]) == 1
    assert [row["key"] for row in store.attempts()] == ["E"]
    assert store.db.execute("SELECT COUNT(*) FROM attempt_positions").fetchone()[0] == 2

    store.reset_statistics(STANDARD_PROFILE.id, today_only=False)
    assert store.attempts() == []
    assert store.daily_time() == {}
    assert store.reviews("standard") == {}
    assert store.position_history("standard", "Chord") == {}
    assert store.db.execute("SELECT COUNT(*) FROM attempt_positions").fetchone()[0] == 1
    store.select_profile(alex.id)
    assert [row["key"] for row in store.attempts()] == ["F"]
    assert store.daily_time() == {today.isoformat(): 5}
    assert store.reviews("standard")["F"].attempts == 1
    store.close()
