import pytest

from guitar_practice.chord_sets import CHORD_SETS, difficulty
from guitar_practice.chords import OPEN_MAJOR, OPEN_MINOR, POWER, validate
from guitar_practice.music import STANDARD, TUNINGS


def test_guided_catalog_contains_requested_and_additional_selections():
    required = {
        "Common",
        "Very common",
        "Easy",
        "Medium",
        "Hard",
        "Punk",
        "Progressive metal",
        "Metal",
        "60s rock",
        "70s rock",
    }
    assert required <= CHORD_SETS.keys()
    assert len(CHORD_SETS.keys() - required) >= 20
    for selection in CHORD_SETS.values():
        chords = selection.chords(STANDARD)
        assert len(chords) >= 4
        if selection.symbols:
            assert [chord.symbol for chord in chords] == selection.symbols.split()


@pytest.mark.parametrize("tuning", TUNINGS.values(), ids=lambda tuning: tuning.name)
def test_every_selection_uses_valid_available_voicings(tuning):
    for selection in CHORD_SETS.values():
        chords = selection.chords(tuning)
        assert chords
        for chord, voicings in chords.items():
            assert voicings and all(v.chord == chord and validate(v, tuning) for v in voicings)


def test_difficulty_and_style_filters_apply_to_alternative_voicings_too():
    for level in ("Easy", "Medium", "Hard"):
        assert all(
            difficulty(shape) == level
            for shapes in CHORD_SETS[level].chords(STANDARD).values()
            for shape in shapes
        )
    assert all(
        shape.category in (OPEN_MAJOR, OPEN_MINOR)
        for shapes in CHORD_SETS["Very common"].chords(STANDARD).values()
        for shape in shapes
    )
    assert all(
        shape.category == POWER and shape.played[0].string == 6
        for shapes in CHORD_SETS["Thrash metal"].chords(STANDARD).values()
        for shape in shapes
    )
