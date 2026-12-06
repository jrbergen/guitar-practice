"""Curated and movable guitar voicings with independent pitch validation."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

from .music import FRETS, KEY_NAMES, STANDARD, STRINGS, Position, Tuning, degree_name, note_name

# Semitones and conventional degree labels are both needed for chord spelling.
QUALITIES = {
    "major": ("", ((0, "1"), (4, "3"), (7, "5"))),
    "minor": ("m", ((0, "1"), (3, "♭3"), (7, "5"))),
    "power": ("5", ((0, "1"), (7, "5"))),
    "major seventh": ("maj7", ((0, "1"), (4, "3"), (7, "5"), (11, "7"))),
    "minor seventh": ("m7", ((0, "1"), (3, "♭3"), (7, "5"), (10, "♭7"))),
    "dominant seventh": ("7", ((0, "1"), (4, "3"), (7, "5"), (10, "♭7"))),
    "suspended second": ("sus2", ((0, "1"), (2, "2"), (7, "5"))),
    "suspended fourth": ("sus4", ((0, "1"), (5, "4"), (7, "5"))),
    "add ninth": ("add9", ((0, "1"), (4, "3"), (7, "5"), (2, "9"))),
    "diminished": ("dim", ((0, "1"), (3, "♭3"), (6, "♭5"))),
    "augmented": ("aug", ((0, "1"), (4, "3"), (8, "♯5"))),
    "dominant ninth": ("9", ((0, "1"), (4, "3"), (7, "5"), (10, "♭7"), (2, "9"))),
    "minor ninth": ("m9", ((0, "1"), (3, "♭3"), (7, "5"), (10, "♭7"), (2, "9"))),
    "major ninth": ("maj9", ((0, "1"), (4, "3"), (7, "5"), (11, "7"), (2, "9"))),
}


@dataclass(frozen=True)
class Chord:
    root: int
    quality: str
    bass: int | None = None

    @property
    def root_name(self) -> str:
        return KEY_NAMES[self.root]

    @property
    def symbol(self) -> str:
        suffix = QUALITIES[self.quality][0]
        bass = "" if self.bass is None else f"/{self.tone_name(self.bass)}"
        return f"{self.root_name}{suffix}{bass}"

    @property
    def title(self) -> str:
        if self.quality == "power" or self.bass is not None:
            return self.symbol
        return f"{self.root_name} {self.quality}"

    @property
    def tones(self) -> tuple[tuple[int, str], ...]:
        return QUALITIES[self.quality][1]

    def tone_name(self, pitch_class: int) -> str:
        relative = (pitch_class - self.root) % 12
        for semitones, degree in self.tones:
            if relative == semitones:
                return degree_name(self.root_name, semitones, int(degree.lstrip("♭♯")))
        return note_name(pitch_class, octave=False)


@dataclass(frozen=True)
class Stop:
    string: int
    fret: int | None
    finger: str = ""

    @property
    def position(self) -> Position | None:
        return None if self.fret is None else Position(self.string, self.fret)


@dataclass(frozen=True)
class Barre:
    fret: int
    low_string: int
    high_string: int
    finger: str = "1"

    def covers(self, stop: Stop) -> bool:
        return self.high_string <= stop.string <= self.low_string and stop.fret == self.fret


@dataclass(frozen=True)
class Voicing:
    chord: Chord
    name: str
    stops: tuple[Stop, ...]
    barre: Barre | None = None
    technique: str = ""
    category: str = ""

    @property
    def key(self) -> str:
        fingers = "".join(stop.finger or "-" for stop in self.stops)
        return f"{self.chord.symbol}:{','.join(str(s.fret) if s.fret is not None else 'x' for s in self.stops)}:{fingers}"

    @property
    def played(self) -> tuple[Position, ...]:
        return tuple(pos for stop in self.stops if (pos := stop.position) is not None)

    @property
    def tab(self) -> str:
        return "\n".join(
            f"{stop.string} |---{str(stop.fret) if stop.fret is not None else 'x'}---|"
            for stop in reversed(self.stops)
        )


def validate(voicing: Voicing, tuning: Tuning) -> bool:
    if tuple(stop.string for stop in voicing.stops) != STRINGS:
        return False
    if any(
        (stop.fret is not None and not 0 <= stop.fret <= FRETS)
        or (stop.fret in (None, 0) and stop.finger)
        or (stop.fret and stop.finger not in "1234T")
        or (stop.fret and len(stop.finger) != 1)
        for stop in voicing.stops
    ):
        return False
    barre = voicing.barre
    if barre:
        if not (
            0 < barre.fret <= FRETS
            and 1 <= barre.high_string < barre.low_string <= 6
            and barre.finger in ("1", "2", "3", "4")
        ):
            return False
        for stop in voicing.stops:
            if barre.high_string <= stop.string <= barre.low_string:
                if stop.fret is not None and stop.fret < barre.fret:
                    return False
                if stop.fret == barre.fret and stop.finger != barre.finger:
                    return False
        if sum(barre.covers(stop) for stop in voicing.stops) < 2:
            return False
    fingers = [
        stop.finger for stop in voicing.stops if stop.finger and not (barre and barre.covers(stop))
    ]
    if len(set(fingers)) != len(fingers) or (barre and barre.finger in fingers):
        return False
    played = [tuning.pitch(pos) for pos in voicing.played]
    expected = {(voicing.chord.root + semitones) % 12 for semitones, _ in voicing.chord.tones}
    bass = voicing.chord.root if voicing.chord.bass is None else voicing.chord.bass
    return bool(played) and {pitch % 12 for pitch in played} == expected and min(played) % 12 == bass


@dataclass(frozen=True)
class Shape:
    quality: str
    root_string: int
    frets: str
    fingers: str
    label: str
    category: str
    technique: str
    barre: tuple[int, int, int] | tuple[int, int, int, str] | None = None
    bass_interval: int | None = None

    def build(self, tuning: Tuning, shift: int = 0) -> Voicing:
        stops = tuple(
            Stop(string, None if fret == "x" else int(fret) + shift, "" if finger == "-" else finger)
            for string, fret, finger in zip(STRINGS, self.frets, self.fingers, strict=True)
        )
        root_stop = stops[6 - self.root_string]
        assert root_stop.position is not None
        root = tuning.pitch(root_stop.position) % 12
        bass = None if self.bass_interval is None else (root + self.bass_interval) % 12
        barre = None if self.barre is None else Barre(self.barre[0] + shift, *self.barre[1:])
        return Voicing(
            Chord(root, self.quality, bass), self.label, stops, barre, self.technique, self.category
        )


OPEN_MAJOR = "Open major"
OPEN_MINOR = "Open minor"
POWER = "Power chords"
BARRE = "Major / minor barre"
SEVENTH = "Seventh chords"
SUSPENDED = "Suspended chords"
ADD = "Add chords"
DIM_AUG = "Diminished / augmented"
EXTENDED = "Extended chords"
INVERSIONS = "Inversions"

CATEGORIES = (
    OPEN_MAJOR,
    OPEN_MINOR,
    POWER,
    BARRE,
    SEVENTH,
    SUSPENDED,
    ADD,
    DIM_AUG,
    EXTENDED,
    INVERSIONS,
)
BEGINNER = (OPEN_MAJOR, OPEN_MINOR, POWER)


OPEN_SHAPES = (
    Shape(
        "major",
        6,
        "022100",
        "-231--",
        "Open E shape",
        OPEN_MAJOR,
        "Strum all six strings. Arch your index so the open B string rings.",
    ),
    Shape(
        "major",
        5,
        "x02220",
        "--123-",
        "Open A shape",
        OPEN_MAJOR,
        "Start at string 5. Cluster the three fingertips close to the second fret.",
    ),
    Shape(
        "major",
        5,
        "x02220",
        "--213-",
        "Open A · alternate",
        OPEN_MAJOR,
        "Tuck your index between the middle and ring fingers to prepare for an E-to-A change.",
    ),
    Shape(
        "major",
        4,
        "xx0232",
        "---132",
        "Open D shape",
        OPEN_MAJOR,
        "Strum from string 4. Keep your ring finger arched over the high E.",
    ),
    Shape(
        "major",
        6,
        "320003",
        "21---3",
        "Open G · three fingers",
        OPEN_MAJOR,
        "Keep the fretted bass strings clear of the open D. Strum all six.",
    ),
    Shape(
        "major",
        6,
        "320033",
        "21--34",
        "Open G · four fingers",
        OPEN_MAJOR,
        "Keep the two highest strings anchored when moving to D.",
    ),
    Shape(
        "major",
        5,
        "x32010",
        "-32-1-",
        "Open C shape",
        OPEN_MAJOR,
        "Start on string 5. Arch your index so string 1 rings open.",
    ),
    Shape(
        "minor",
        6,
        "022000",
        "-23---",
        "Open Em shape",
        OPEN_MINOR,
        "Use only two fingertips and let the other four strings ring.",
    ),
    Shape(
        "minor",
        5,
        "x02210",
        "--231-",
        "Open Am shape",
        OPEN_MINOR,
        "Start at string 5. Keep the high E clear of your index finger.",
    ),
    Shape(
        "minor",
        4,
        "xx0231",
        "---231",
        "Open Dm shape",
        OPEN_MINOR,
        "Use the open D as the bass and let the first string ring clearly.",
    ),
    Shape(
        "power",
        6,
        "022xxx",
        "-34---",
        "Open E5 shape",
        POWER,
        "Strike strings 6–4. Lightly touch the remaining strings to mute them.",
    ),
    Shape(
        "power", 5, "x022xx", "--34--", "Open A5 shape", POWER, "Strike strings 5–3. Avoid the low E."
    ),
    Shape(
        "dominant seventh",
        6,
        "020100",
        "-2-1--",
        "Open E7 shape",
        SEVENTH,
        "Let the open D ring. It provides the minor seventh.",
    ),
    Shape(
        "dominant seventh",
        5,
        "x02020",
        "--2-3-",
        "Open A7 shape",
        SEVENTH,
        "Start at string 5 and keep the open G clear.",
    ),
    Shape(
        "dominant seventh",
        4,
        "xx0212",
        "---213",
        "Open D7 shape",
        SEVENTH,
        "Start at string 4. Listen for the tension between C and F♯.",
    ),
    Shape(
        "major seventh",
        5,
        "x32000",
        "-32---",
        "Open Cmaj7 shape",
        SEVENTH,
        "Let the open B ring alongside the fretted C.",
    ),
    Shape(
        "major seventh",
        5,
        "x02120",
        "--213-",
        "Open Amaj7 shape",
        SEVENTH,
        "Fit your index between the other fretted strings and keep high E open.",
    ),
    Shape(
        "minor seventh",
        5,
        "x02010",
        "--2-1-",
        "Open Am7 shape",
        SEVENTH,
        "Let the G string ring between the two fretted notes.",
    ),
    Shape(
        "minor seventh",
        6,
        "020000",
        "-2----",
        "Open Em7 shape",
        SEVENTH,
        "Strum all strings and make sure the middle finger clears the open D.",
    ),
    Shape(
        "suspended second",
        5,
        "x02200",
        "--12--",
        "Open Asus2 shape",
        SUSPENDED,
        "Let the open B ring. It gives the chord its suspended second.",
    ),
    Shape(
        "suspended fourth",
        4,
        "xx0233",
        "---134",
        "Open Dsus4 shape",
        SUSPENDED,
        "Keep your D shape and add the little finger on high E.",
    ),
    Shape(
        "add ninth",
        5,
        "x32033",
        "-21-34",
        "Open Cadd9 shape",
        ADD,
        "Keep the ring and little fingers in place when switching to four-finger G.",
    ),
    Shape(
        "major",
        5,
        "032010",
        "-32-1-",
        "Open C/E shape",
        INVERSIONS,
        "Include the open low E deliberately. It puts the third in the bass.",
        bass_interval=4,
    ),
    Shape(
        "major",
        4,
        "2x0232",
        "1--243",
        "Open D/F♯ · index bass",
        INVERSIONS,
        "Let your index lightly touch the A string while fretting the bass note.",
        bass_interval=4,
    ),
    Shape(
        "major",
        4,
        "2x0232",
        "T--132",
        "Open D/F♯ · thumb bass",
        INVERSIONS,
        "If your hand reaches comfortably, wrap the thumb just over the edge and mute string 5.",
        bass_interval=4,
    ),
)

MOVABLE_SHAPES = (
    Shape(
        "power",
        6,
        "022xxx",
        "134---",
        "Root on string 6",
        POWER,
        "Use index, ring and little finger. Keep strings 3–1 muted.",
    ),
    Shape(
        "power",
        5,
        "x022xx",
        "-134--",
        "Root on string 5",
        POWER,
        "Mute string 6 with the tip of your index finger.",
    ),
    Shape(
        "power",
        4,
        "xx023x",
        "--134-",
        "Root on string 4",
        POWER,
        "Use a short stroke across strings 4–2.",
    ),
    Shape(
        "power",
        6,
        "000xxx",
        "111---",
        "Drop-tuning power chord",
        POWER,
        "Hold the three low strings with one index-finger barre.",
        (0, 6, 4),
    ),
    Shape(
        "major",
        6,
        "022100",
        "134211",
        "Movable E major shape",
        BARRE,
        "Roll the index slightly onto its edge. Check the first and second strings separately.",
        (0, 6, 1),
    ),
    Shape(
        "minor",
        6,
        "022000",
        "134111",
        "Movable E minor shape",
        BARRE,
        "Check the third string under the barre before strumming all six.",
        (0, 6, 1),
    ),
    Shape(
        "major",
        5,
        "x0222x",
        "-1333-",
        "Movable A major shape",
        BARRE,
        "Flatten the ring finger across the middle three strings and mute the outside strings.",
        (2, 4, 2, "3"),
    ),
    Shape(
        "major",
        4,
        "xx2100",
        "--3211",
        "Compact F shape",
        BARRE,
        "Bar the two highest strings and start the strum on string 4.",
        (0, 2, 1),
    ),
    Shape(
        "minor",
        5,
        "x02210",
        "-13421",
        "Movable A minor shape",
        BARRE,
        "Mute string 6 with the tip of the index while the index bars strings 5–1.",
        (0, 5, 1),
    ),
    Shape(
        "major",
        6,
        "0xx100",
        "1--211",
        "Four-string E major shape",
        BARRE,
        "Lightly mute the skipped strings and keep the index pressure near the two outer strings.",
        (0, 6, 1),
    ),
    Shape(
        "dominant seventh",
        5,
        "x0202x",
        "-1324-",
        "Four-string seventh",
        SEVENTH,
        "Use a compact stroke on strings 5–2.",
    ),
    Shape(
        "diminished",
        5,
        "x0121x",
        "-1243-",
        "Four-string diminished triad",
        DIM_AUG,
        "Mute the outside strings and pick each inner string to check it.",
    ),
    Shape(
        "augmented",
        5,
        "x0322x",
        "-1423-",
        "Four-string augmented triad",
        DIM_AUG,
        "Keep the two fingers on the same fret staggered so each string rings.",
    ),
    Shape(
        "dominant ninth",
        5,
        "x10111",
        "-21333",
        "Root on string 5 · ninth",
        EXTENDED,
        "Bar the top three strings with the ring finger and mute string 6.",
        (1, 3, 1, "3"),
    ),
    Shape(
        "minor ninth",
        5,
        "x20222",
        "-21333",
        "Root on string 5 · minor ninth",
        EXTENDED,
        "Pick strings 5–2 individually to check the clustered fingering.",
        (2, 3, 1, "3"),
    ),
    Shape(
        "major ninth",
        5,
        "x10211",
        "-21433",
        "Root on string 5 · major ninth",
        EXTENDED,
        "Arch the little finger and start your strum on string 5.",
        (1, 2, 1, "3"),
    ),
)

DROP_OPEN = Shape(
    "power",
    6,
    "000xxx",
    "------",
    "Open drop-tuning power chord",
    POWER,
    "Strike the three open bass strings. Use your fretting hand to mute the upper strings.",
)


def _translated_tuning(shape: Shape, tuning: Tuning) -> bool:
    # Preserve the curated open chord when its played strings have been shifted equally.
    offsets = {
        pitch - standard
        for fret, pitch, standard in zip(shape.frets, tuning.pitches, STANDARD.pitches, strict=True)
        if fret != "x"
    }
    return len(offsets) == 1


@lru_cache(maxsize=32)
def library(tuning: Tuning) -> tuple[Voicing, ...]:
    result: dict[str, Voicing] = {}
    for shape in (*OPEN_SHAPES, DROP_OPEN):
        voicing = shape.build(tuning)
        if (shape is DROP_OPEN or _translated_tuning(shape, tuning)) and validate(voicing, tuning):
            result.setdefault(voicing.key, voicing)
    for shift in range(1, 13):
        for shape in MOVABLE_SHAPES:
            voicing = shape.build(tuning, shift)
            if validate(voicing, tuning):
                result.setdefault(voicing.key, voicing)
    return tuple(result.values())


def grouped_chords(
    tuning: Tuning, categories: tuple[str, ...] = CATEGORIES
) -> dict[Chord, tuple[Voicing, ...]]:
    result: dict[Chord, list[Voicing]] = {}
    for voicing in library(tuning):
        if voicing.category in categories:
            result.setdefault(voicing.chord, []).append(voicing)

    def preference(shape: Voicing) -> tuple[int, int, int, int]:
        played = shape.played
        top = max(p.fret for p in played)
        span = played[0].string - played[-1].string + 1
        barre_width = 0 if shape.barre is None else shape.barre.low_string - shape.barre.high_string + 1
        return (int(not any(p.fret == 0 for p in played)), span - len(played), top, barre_width)

    return {chord: tuple(sorted(shapes, key=preference)) for chord, shapes in result.items()}
