from dataclasses import replace

import pytest

from guitar_practice.chord_info import describe_chord
from guitar_practice.chords import (
    CATEGORIES,
    DIM_AUG,
    DROP_OPEN,
    MOVABLE_SHAPES,
    OPEN_SHAPES,
    Chord,
    Stop,
    grouped_chords,
    library,
    validate,
)
from guitar_practice.music import (
    STANDARD,
    TUNINGS,
    Position,
    Tuning,
    frequency,
    octave_of,
    parse_note,
    positions,
)
from guitar_practice.voicing_difficulty import voicing_difficulty


def test_standard_fretboard_spans_six_strings_and_twenty_four_frets():
    assert len(positions()) == 150
    assert STANDARD.pitch(Position(6, 0)) == 40
    assert STANDARD.pitch(Position(1, 24)) == 88
    assert STANDARD.name_of(STANDARD.pitch(Position(5, 3))) == "C3"
    assert STANDARD.occurrences(59, exact=True) == (
        Position(6, 19),
        Position(5, 14),
        Position(4, 9),
        Position(3, 4),
        Position(2, 0),
    )


def test_pitch_octaves_and_reference_frequency():
    assert octave_of(59) == 3
    assert octave_of(60) == 4
    assert octave_of(0) == -1
    assert frequency(69) == 440
    assert frequency(57) == 220
    assert frequency(81, 432) == 864
    assert frequency(60) == pytest.approx(261.625565)


@pytest.mark.parametrize(
    ("left", "right"), [("C#4", "D♭4"), ("F♯3", "Gb3"), ("B#3", "C4"), ("Cb4", "B3"), ("E##4", "F#4")]
)
def test_enharmonic_equivalence_resolves_octave_at_letter_boundaries(left, right):
    assert parse_note(left) == parse_note(right)


def test_alternate_and_reentrant_custom_tuning():
    assert TUNINGS["Drop D"].pitch(Position(6, 12)) == 50
    assert TUNINGS["Drop C"].pitch(Position(6, 0)) == 36
    assert TUNINGS["E♭ standard"].string_name(6) == "E♭2"
    assert TUNINGS["D standard"].pitch(Position(1, 0)) == 62
    custom = Tuning.custom("G4, C4; E4 A4 D4 F4")
    assert custom.pitches == (67, 60, 64, 69, 62, 65)
    with pytest.raises(ValueError, match="six"):
        Tuning.custom("E A D G B E")
    with pytest.raises(ValueError):
        Position(7, 0)


def test_theory_spells_chord_degrees():
    diminished = Chord(1, "diminished")
    assert [diminished.tone_name((diminished.root + pc) % 12) for pc, _ in diminished.tones] == [
        "D♭",
        "F♭",
        "A♭♭",
    ]
    assert Chord(0, "minor", 3).symbol == "Cm/E♭"


def test_all_library_chords_have_distinct_notes_in_each_tuning():
    for tuning in TUNINGS.values():
        descriptions = [describe_chord(chord) for chord in grouped_chords(tuning)]
        assert all(descriptions)
        assert len(set(descriptions)) == len(descriptions)


def test_chord_notes_use_the_actual_chord_tones_and_bass():
    assert "F♯ and C♯" in describe_chord(Chord(6, "power"))
    assert "Dm7–G7–C" in describe_chord(Chord(2, "minor seventh"))
    assert "C/E puts E in the bass" in describe_chord(Chord(0, "major", 4))


def test_all_curated_standard_examples_are_valid_and_use_all_categories():
    for shape in OPEN_SHAPES:
        assert validate(shape.build(STANDARD), STANDARD), shape.label
    for shape in MOVABLE_SHAPES:
        if shape.label != "Drop-tuning power chord":
            assert validate(shape.build(STANDARD, 1), STANDARD), shape.label
    assert {shape.category for shape in library(STANDARD)} == set(CATEGORIES)
    assert grouped_chords(STANDARD)[Chord(0, "major")][0].name == "Open C shape"
    assert any(v.category == DIM_AUG for v in library(STANDARD))


def test_alternative_shapes_are_transposed_or_rejected_if_they_do_not_fit():
    open_e = grouped_chords(STANDARD)[Chord(4, "major")][0]
    drop_d = TUNINGS["Drop D"]
    assert not validate(open_e, drop_d)
    assert validate(DROP_OPEN.build(drop_d), drop_d)
    assert DROP_OPEN.build(drop_d).chord.symbol == "D5"
    assert not validate(DROP_OPEN.build(STANDARD), STANDARD)
    for tuning in (*TUNINGS.values(), Tuning.custom("D2 A2 D3 F#3 A3 D4")):
        for voicing in library(tuning):
            assert validate(voicing, tuning)
            assert voicing.about.strip()
            assert all(p.fret <= 24 for p in voicing.played)


def test_validation_rejects_missing_tones_and_reused_fingers():
    c = grouped_chords(STANDARD)[Chord(0, "major")][0]
    assert not validate(replace(c, stops=(Stop(6, 0), *c.stops[1:])), STANDARD)
    assert not validate(replace(c, stops=c.stops[:2] + (Stop(4, 2, "3"),) + c.stops[3:]), STANDARD)


def test_voicing_difficulty_distinguishes_stretch_and_finger_positions():
    groups = grouped_chords(STANDARD)
    d = groups[Chord(2, "major")][0]
    c = groups[Chord(0, "major")][0]
    assert voicing_difficulty(d) < voicing_difficulty(c)

    a, tucked_index, *_ = groups[Chord(9, "major")]
    assert a.played == tucked_index.played
    assert voicing_difficulty(a) < voicing_difficulty(tucked_index)

    compact_f = next(shape for shape in MOVABLE_SHAPES if shape.label == "Compact F shape")
    assert voicing_difficulty(compact_f.build(STANDARD, 5)) < voicing_difficulty(
        compact_f.build(STANDARD, 1)
    )


def test_voicing_difficulty_counts_barre_width_and_the_strings_it_holds():
    drop_d = TUNINGS["Drop D"]
    shape = next(shape for shape in MOVABLE_SHAPES if shape.label == "Drop-tuning power chord")
    three_notes = shape.build(drop_d, 2)
    wide_barre = replace(
        three_notes, stops=three_notes.stops[:2] + (Stop(4, None),) + three_notes.stops[3:]
    )
    assert three_notes.barre is not None
    short_barre = replace(wide_barre, barre=replace(three_notes.barre, high_string=5))

    assert all(validate(voicing, drop_d) for voicing in (short_barre, wide_barre, three_notes))
    assert voicing_difficulty(short_barre) < voicing_difficulty(wide_barre) < voicing_difficulty(three_notes)
