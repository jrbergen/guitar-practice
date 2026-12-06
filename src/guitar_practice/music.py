"""Pitch, tuning and fretboard positions, independent of Qt."""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Final

STRINGS: Final = (6, 5, 4, 3, 2, 1)
FRETS: Final = 24
NATURAL: Final = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
SHARPS: Final = ("C", "C♯", "D", "D♯", "E", "F", "F♯", "G", "G♯", "A", "A♯", "B")
FLATS: Final = ("C", "D♭", "D", "E♭", "E", "F", "G♭", "G", "A♭", "A", "B♭", "B")
KEY_NAMES: Final = ("C", "D♭", "D", "E♭", "E", "F", "F♯", "G", "A♭", "A", "B♭", "B")
INTERVALS: Final = (
    "Unison",
    "Minor second",
    "Major second",
    "Minor third",
    "Major third",
    "Perfect fourth",
    "Tritone",
    "Perfect fifth",
    "Minor sixth",
    "Major sixth",
    "Minor seventh",
    "Major seventh",
    "Octave",
)
SCALES: Final = {
    "Major": (0, 2, 4, 5, 7, 9, 11),
    "Natural minor": (0, 2, 3, 5, 7, 8, 10),
    "Major pentatonic": (0, 2, 4, 7, 9),
    "Minor pentatonic": (0, 3, 5, 7, 10),
    "Blues": (0, 3, 5, 6, 7, 10),
    "Dorian": (0, 2, 3, 5, 7, 9, 10),
    "Mixolydian": (0, 2, 4, 5, 7, 9, 10),
    "Chromatic": tuple(range(12)),
}


@dataclass(frozen=True)
class ParsedNote:
    pitch_class: int
    midi: int | None


def parse_note(text: str) -> ParsedNote:
    match = re.fullmatch(r"([a-gA-G])([#♯b♭]{0,2})(-?\d+)?", text.strip())
    if not match:
        raise ValueError(f"Use a note like C, F# or B♭3. Received {text!r}.")
    letter, accidental, octave = match.groups()
    offset = sum(1 if char in "#♯" else -1 for char in accidental)
    value = NATURAL[letter.upper()] + offset
    return ParsedNote(value % 12, None if octave is None else 12 * (int(octave) + 1) + value)


def octave_of(midi: int) -> int:
    return midi // 12 - 1


def note_name(midi: int, octave: bool = True, flats: bool = False) -> str:
    name = (FLATS if flats else SHARPS)[midi % 12]
    return f"{name}{octave_of(midi)}" if octave else name


def frequency(midi: int, reference: float = 440.0) -> float:
    return reference * 2 ** ((midi - 69) / 12)


def degree_name(root_name: str, semitones: int, degree: int) -> str:
    letters = tuple(NATURAL)
    letter = letters[(letters.index(root_name[0]) + degree - 1) % 7]
    pitch_class = (parse_note(root_name).pitch_class + semitones) % 12
    offset = (pitch_class - NATURAL[letter] + 6) % 12 - 6
    return letter + ("♯" * offset if offset >= 0 else "♭" * -offset)


@dataclass(frozen=True, order=True)
class Position:
    string: int
    fret: int

    def __post_init__(self) -> None:
        if self.string not in STRINGS or not 0 <= self.fret <= FRETS:
            raise ValueError("A position needs string 1–6 and fret 0–24.")


@dataclass(frozen=True)
class Tuning:
    name: str
    pitches: tuple[int, ...]

    def __post_init__(self) -> None:
        if len(self.pitches) != 6 or any(not 0 <= midi <= 127 for midi in self.pitches):
            raise ValueError("Enter six open-string pitches in MIDI range 0–127.")

    @property
    def key(self) -> str:
        return "-".join(map(str, self.pitches))

    def pitch(self, position: Position) -> int:
        return self.pitches[6 - position.string] + position.fret

    def string_name(self, string: int, octave: bool = True) -> str:
        return self.name_of(self.pitch(Position(string, 0)), octave)

    def name_of(self, midi: int, octave: bool = True) -> str:
        return note_name(midi, octave, self.name == "E♭ standard")

    def occurrences(self, pitch: int, exact: bool = False) -> tuple[Position, ...]:
        return tuple(
            pos
            for pos in positions()
            if (self.pitch(pos) == pitch if exact else self.pitch(pos) % 12 == pitch % 12)
        )

    @classmethod
    def custom(cls, text: str) -> Tuning:
        notes = tuple(parse_note(token).midi for token in re.split(r"[\s,;/]+", text.strip()))
        if len(notes) != 6 or any(note is None for note in notes):
            raise ValueError("Enter six notes with octaves, from string 6 to string 1.")
        return cls("Custom", tuple(note for note in notes if note is not None))


def positions(
    strings: tuple[int, ...] = STRINGS, minimum: int = 0, maximum: int = FRETS
) -> tuple[Position, ...]:
    return tuple(Position(string, fret) for string in strings for fret in range(minimum, maximum + 1))


TUNINGS: Final = {
    name: Tuning(name, pitches)
    for name, pitches in {
        "E standard": (40, 45, 50, 55, 59, 64),
        "E♭ standard": (39, 44, 49, 54, 58, 63),
        "D standard": (38, 43, 48, 53, 57, 62),
        "Drop D": (38, 45, 50, 55, 59, 64),
        "Drop C": (36, 43, 48, 53, 57, 62),
    }.items()
}
STANDARD: Final = TUNINGS["E standard"]
