import pytest

from guitar_practice.music import FRETS, SCALES, STANDARD, TUNINGS, Position, parse_note
from guitar_practice.scale_patterns import scale_pattern


@pytest.mark.parametrize("name", SCALES)
def test_scale_patterns_start_on_the_selected_fret_and_cover_two_octaves(name):
    tuning = TUNINGS["Drop D"]
    start = Position(6, 5)
    root = tuning.pitch(start)
    pattern = scale_pattern(tuning, name, start, 2)
    assert pattern is not None
    assert pattern.start == start
    intervals = (*SCALES[name], *(interval + 12 for interval in SCALES[name]), 24)
    assert tuple(tuning.pitch(pos) - root for pos in pattern.path) == intervals
    assert tuple(pos.string for pos in pattern.path) == tuple(
        sorted((pos.string for pos in pattern.path), reverse=True)
    )
    assert [parse_note(note).pitch_class for note in pattern.note_names(tuning)] == [
        (root + interval) % 12 for interval in intervals
    ]
    assert [degree for degree in pattern.degrees if degree == "1"] == ["1", "1", "1"]


def test_minor_pentatonic_stays_in_the_standard_fifth_fret_box():
    pattern = scale_pattern(STANDARD, "Minor pentatonic", Position(6, 5), 2)
    assert pattern is not None
    assert pattern.path == tuple(
        Position(string, fret)
        for string, frets in ((6, (5, 8)), (5, (5, 7)), (4, (5, 7)), (3, (5, 7)), (2, (5, 8)), (1, (5,)))
        for fret in frets
    )


def test_open_and_high_fret_patterns_respect_the_neck_length():
    pattern = scale_pattern(STANDARD, "Minor pentatonic", Position(1, 0), 2)
    assert pattern is not None
    assert pattern.path[-1] == Position(1, FRETS)
    assert scale_pattern(STANDARD, "Major", Position(1, 13), 1) is None
    assert scale_pattern(STANDARD, "Major", Position(6, FRETS), 2) is not None
