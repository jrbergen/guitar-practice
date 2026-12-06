from dataclasses import replace
from random import Random

import pytest

from guitar_practice.exercises import Config, Kind, STAGES, generate, hand_finger
from guitar_practice.learning import DAY, Rating, Review, reschedule, select
from guitar_practice.music import STANDARD, TUNINGS, Position
from guitar_practice.store import Attempt, Store


def test_every_learning_stage_yields_answerable_questions():
    for stage in STAGES.values():
        cards = generate(STANDARD, stage)
        assert cards and len(set(card.key for card in cards)) == len(cards)
        for card in cards:
            assert card.answer
            assert set(card.answer) <= set(stage.allowed)


def test_specific_note_and_open_string_filters():
    config = Config(
        strings=(5,),
        minimum=0,
        maximum=24,
        include_open=False,
        kinds=(Kind.LOCATE, Kind.EVERY),
        specific=frozenset({9}),
    )
    cards = generate(STANDARD, config)
    assert len(cards) == 2
    assert all(card.answer == (Position(5, 12), Position(5, 24)) for card in cards)
    strict = generate(STANDARD, replace(config, alternatives=False))
    assert strict[0].answer == (Position(5, 12),)
    assert strict[1].answer == (Position(5, 12), Position(5, 24))
    assert generate(STANDARD, replace(config, notes="Accidentals")) == ()


def test_relative_navigation_uses_the_current_tuning():
    tuning = TUNINGS["Drop D"]
    kinds = (Kind.ADJACENT, Kind.OCTAVE, Kind.SEMITONE, Kind.FIFTH)
    config = Config(maximum=16, notes="Chromatic", kinds=kinds)
    by_kind = {kind: set() for kind in kinds}
    for card in generate(tuning, config):
        target = {Kind.ADJACENT: 0, Kind.OCTAVE: 12, Kind.SEMITONE: 1, Kind.FIFTH: 7}[card.kind]
        initial = tuning.pitch(card.source)
        assert all(tuning.pitch(pos) == initial + target for pos in card.answer)
        if card.kind == Kind.ADJACENT:
            assert all(abs(pos.string - card.source.string) == 1 for pos in card.answer)
        by_kind[card.kind].add(card.source)
    assert all(by_kind.values())
    assert hand_finger(Position(6, 0), None) == "O"
    assert hand_finger(Position(6, 7), 5) == "3"
    assert hand_finger(Position(6, 7), 2) == ""


def test_repeated_pitch_class_is_one_card_and_exact_pitch_is_distinct():
    config = Config(strings=(5,), maximum=24, specific=frozenset({9}), kinds=(Kind.LOCATE,))
    assert len(generate(STANDARD, config)) == 1
    cards = generate(STANDARD, replace(config, kinds=(Kind.PITCH,)))
    assert [card.pitch for card in cards] == [45, 57, 69]


def test_schedule_increases_intervals_and_resets_after_a_lapse():
    now = 100000.0
    assert reschedule(None, Rating.AGAIN, now) == Review(now + 600, 600 / DAY, 1, 1)
    first = reschedule(None, Rating.GOOD, now)
    assert first.due == now + DAY
    good = reschedule(first, Rating.GOOD, now)
    assert good.interval == pytest.approx(2.2)
    easy = reschedule(good, Rating.EASY, now)
    assert easy.interval == pytest.approx(7.04)
    assert reschedule(easy, Rating.HARD, now).interval == pytest.approx(8.448)
    assert reschedule(easy, Rating.AGAIN, now).lapses == 1


def test_adaptive_mix_includes_due_unseen_and_consolidation():
    reviews = {"weak": Review(1, lapses=3), "due": Review(4), "later": Review(50)}
    items = [(key, key) for key in ("new", "due", "later", "weak", "another")]
    adaptive = select(items, 5, "Adaptive", reviews, 10, Random(42))
    assert adaptive[0] == "weak"
    assert adaptive[2:4] == ["later", "due"]
    assert {adaptive[1], adaptive[4]} == {"new", "another"}
    assert select(items, 7, "Sequential", reviews, 10, Random(42)) == [
        "new",
        "due",
        "later",
        "weak",
        "another",
        "new",
        "due",
    ]
    assert len(set(select(items, 5, "Random", reviews, 10, Random(42)))) == 5


def test_sqlite_persists_time_progress_and_separate_skills(tmp_path):
    path = tmp_path / "practice.sqlite3"
    s = Store(path)
    tuning = STANDARD.key
    pos = Position(6, 3)
    s.settings({"theme": "Light", "pitches": list(STANDARD.pitches)})
    s.record(
        tuning,
        (
            Attempt("card", "Play G", "Location recall", Rating.AGAIN, False, 2.5, (pos,)),
            Attempt("execute", "Play G", "Execution", Rating.HARD, False, 2.5, (pos, pos), False),
        ),
        8,
        now=100000,
    )
    s.record(tuning, (), 2, now=100000)
    s.record(
        TUNINGS["Drop D"].key,
        (Attempt("card", "Play F", "Location recall", Rating.EASY, True, 1, (pos,)),),
        4,
        now=100000,
    )
    s.close()

    s = Store(path)
    assert s.get("theme") == "Light"
    assert len(s.attempts()) == 2
    assert sum(s.daily_time().values()) == 14
    assert s.reviews(tuning)["card"].lapses == 1
    assert s.reviews(TUNINGS["Drop D"].key)["card"].lapses == 0
    assert s.due(tuning, 100000) == []
    assert [r["key"] for r in s.due(tuning, 101000)] == ["card"]
    assert len(s.position_history(tuning, "Execution")[pos]) == 1
    assert not s.position_history(TUNINGS["Drop D"].key, "Execution")
    s.close()
