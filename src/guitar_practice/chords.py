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
    about: str = ""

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
    about: str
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
            Chord(root, self.quality, bass),
            self.label,
            stops,
            barre,
            self.technique,
            self.category,
            self.about,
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
        "The low open root and three open strings give blues and rock strumming a full sound. "
        "Those strings keep ringing after you lift your fingers, so tight stops need extra muting.",
    ),
    Shape(
        "major",
        5,
        "x02220",
        "--123-",
        "Open A shape",
        OPEN_MAJOR,
        "Start at string 5. Cluster the three fingertips close to the second fret.",
        "Three separate fingertips leave the high string ringing for country strums and picked patterns. "
        "Fitting them side by side at one fret can feel crowded.",
    ),
    Shape(
        "major",
        5,
        "x02220",
        "--213-",
        "Open A · alternate",
        OPEN_MAJOR,
        "Tuck your index between the middle and ring fingers to prepare for an E-to-A change.",
        "Your index can slide along the G string between the open E and A shapes, smoothing blues and country changes. "
        "The tucked index takes practice to fit between the other fingers.",
    ),
    Shape(
        "major",
        4,
        "xx0232",
        "---132",
        "Open D shape",
        OPEN_MAJOR,
        "Strum from string 4. Keep your ring finger arched over the high E.",
        "The high three-string grip leaves the little finger free for suspended-chord embellishments in folk strumming. "
        "Aim the pick carefully to keep the two low strings quiet.",
    ),
    Shape(
        "major",
        6,
        "320003",
        "21---3",
        "Open G · three fingers",
        OPEN_MAJOR,
        "Keep the fretted bass strings clear of the open D. Strum all six.",
        "The open B brings out the major third in folk strumming and fingerpicking. Using three fingers leaves the "
        "little finger free for fills, but the B string has to change when you move to open D.",
    ),
    Shape(
        "major",
        6,
        "320033",
        "21--34",
        "Open G · four fingers",
        OPEN_MAJOR,
        "Keep the ring finger on the B string when moving to D. Both upper fingers can stay down for Cadd9.",
        "The doubled D gives a bright top end, and both upper fingers can stay planted for Cadd9 in acoustic pop. "
        "Using all four fingers makes added fills harder.",
    ),
    Shape(
        "major",
        5,
        "x32010",
        "-32-1-",
        "Open C shape",
        OPEN_MAJOR,
        "Start on string 5. Arch your index so string 1 rings open.",
        "The open G and high E ring around the low root in folk arpeggios. "
        "The grip spans three frets, and the low string needs to stay quiet for a root-position bass.",
    ),
    Shape(
        "minor",
        6,
        "022000",
        "-23---",
        "Open Em shape",
        OPEN_MINOR,
        "Use only two fingertips and let the other four strings ring.",
        "Two fingers leave four open strings for a broad, ringing rock or folk accompaniment. "
        "For clipped rhythms, use your picking hand to stop the open bass.",
    ),
    Shape(
        "minor",
        5,
        "x02210",
        "--231-",
        "Open Am shape",
        OPEN_MINOR,
        "Start at string 5. Keep the high E clear of your index finger.",
        "Keep your index and middle fingers in place when changing to the open C shape in pop and folk. "
        "The low string needs to stay quiet to keep the root in the bass.",
    ),
    Shape(
        "minor",
        4,
        "xx0231",
        "---231",
        "Open Dm shape",
        OPEN_MINOR,
        "Use the open D as the bass and let the first string ring clearly.",
        "This treble-heavy grip brings the minor third to the top for ballads and picked accompaniment. "
        "The reach from fret 1 to 3 takes care, and the short strum can easily catch a lower string.",
    ),
    Shape(
        "power",
        6,
        "022xxx",
        "-34---",
        "Open E5 shape",
        POWER,
        "Strike strings 6–4. Lightly touch the remaining strings to mute them.",
        "The open low root can alternate with full chord hits in a palm-muted rock riff. "
        "Release the fretted notes and the bass still rings, so stop it with your picking hand.",
    ),
    Shape(
        "power",
        5,
        "x022xx",
        "--34--",
        "Open A5 shape",
        POWER,
        "Strike strings 5–3. Avoid the low E.",
        "The open fifth string gives blues-rock riffs a repeating bass under fretted accents. "
        "Keep the strings on either side of the grip quiet when strumming with gain.",
    ),
    Shape(
        "dominant seventh",
        6,
        "020100",
        "-2-1--",
        "Open E7 shape",
        SEVENTH,
        "Let the open D ring. It provides the minor seventh.",
        "Lift the ring finger from the open E shape to bring in the seventh while the bass keeps ringing. "
        "That makes a quick blues change, though the open strings take extra muting for clipped hits.",
    ),
    Shape(
        "dominant seventh",
        5,
        "x02020",
        "--2-3-",
        "Open A7 shape",
        SEVENTH,
        "Start at string 5 and keep the open G clear.",
        "Two fingers leave the open seventh ringing for blues turnarounds and country strums. "
        "The fingers sit on either side of that string, so flattening either tip can choke it.",
    ),
    Shape(
        "dominant seventh",
        4,
        "xx0212",
        "---213",
        "Open D7 shape",
        SEVENTH,
        "Start at string 4. Listen for the tension between C and F♯.",
        "The four-string grip gives folk and blues turnarounds a bright top end without a deep bass. "
        "The compact triangle puts three fingertips close together, and the two low strings need to stay quiet.",
    ),
    Shape(
        "major seventh",
        5,
        "x32000",
        "-32---",
        "Open Cmaj7 shape",
        SEVENTH,
        "Let the open B ring alongside the fretted C.",
        "Lift one finger from the open C shape to expose the major seventh for a soft indie-pop arpeggio. "
        "The three open treble strings sustain through a strum and need extra muting for a clean stop.",
    ),
    Shape(
        "major seventh",
        5,
        "x02120",
        "--213-",
        "Open Amaj7 shape",
        SEVENTH,
        "Fit your index between the other fretted strings and keep high E open.",
        "The open outer notes let the inner seventh stand out in mellow pop or soul accompaniment. "
        "The tucked index can crowd the adjacent fingertips, especially during fast changes.",
    ),
    Shape(
        "minor seventh",
        5,
        "x02010",
        "--2-1-",
        "Open Am7 shape",
        SEVENTH,
        "Let the G string ring between the two fretted notes.",
        "Lift the ring finger from the open Am shape to add the seventh in a folk or soul progression. "
        "The open strings make it resonant, but stopping the chord on a beat takes extra muting.",
    ),
    Shape(
        "minor seventh",
        6,
        "020000",
        "-2----",
        "Open Em7 shape",
        SEVENTH,
        "Strum all strings and make sure the middle finger clears the open D.",
        "One finger leaves five strings open, so the shape doubles as a ringing drone under folk or rock picking. "
        "Keeping the attack short requires picking-hand muting.",
    ),
    Shape(
        "suspended second",
        5,
        "x02200",
        "--12--",
        "Open Asus2 shape",
        SUSPENDED,
        "Let the open B ring. It gives the chord its suspended second.",
        "Add a finger to the B string to resolve into an open A shape, a common acoustic-pop embellishment. "
        "The two open treble strings can ring across changes, so mute them for clipped rhythms.",
    ),
    Shape(
        "suspended fourth",
        4,
        "xx0233",
        "---134",
        "Open Dsus4 shape",
        SUSPENDED,
        "Keep your D shape and add the little finger on high E.",
        "Keep the index and ring fixed and swap the little finger for the middle on the high string to resolve to D. "
        "The move works well in folk-rock strumming but needs a clean little-finger landing.",
    ),
    Shape(
        "add ninth",
        5,
        "x32033",
        "-21-34",
        "Open Cadd9 shape",
        ADD,
        "Keep the ring and little fingers in place when switching to four-finger G.",
        "The top two notes keep ringing through a change to four-finger G in acoustic pop. "
        "All four fingers are occupied, so adding a melody note often means releasing part of the grip.",
    ),
    Shape(
        "major",
        5,
        "032010",
        "-32-1-",
        "Open C/E shape",
        INVERSIONS,
        "Include the open low E deliberately. It puts the third in the bass.",
        "Add the open low string to the C grip for a stepping bass line, as in C–C/E–F in standard tuning. "
        "Letting that string ring into the next chord can blur the bass movement.",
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
        "The index puts the stepwise bass within reach for acoustic-pop lines like G–D/F♯–Em in standard tuning. "
        "The thumb can stay behind the neck, but the three higher notes need a new fingering.",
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
        "The thumb adds a passing bass note for folk fingerpicking while your fingers keep the open D grip. "
        "The wrap can be awkward on a wide neck and still leaves the A string to mute.",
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
        "The low root and doubled octave give palm-muted rock and metal riffs a solid bass attack. "
        "The three-finger reach is widest near the nut, and the higher strings need muting.",
    ),
    Shape(
        "power",
        5,
        "x022xx",
        "-134--",
        "Root on string 5",
        POWER,
        "Mute string 6 with the tip of your index finger.",
        "Use this grip to reach the next power chord across the neck in punk or rock riffs. "
        "The bass has less weight than a sixth-string grip, and the string below the root needs muting.",
    ),
    Shape(
        "power",
        4,
        "xx023x",
        "--134-",
        "Root on string 4",
        POWER,
        "Use a short stroke across strings 4–2.",
        "The higher register cuts through as a chord accent or a second guitar part over a bass line. "
        "It carries less low-end weight, and the pick has to land on three inner strings.",
    ),
    Shape(
        "power",
        6,
        "000xxx",
        "111---",
        "Drop-tuning power chord",
        POWER,
        "Hold the three low strings with one index-finger barre.",
        "A single finger slides the whole chord for fast drop-tuned rock and metal riffs. "
        "Even pressure across all three strings takes practice, especially when alternating stabs and slides.",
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
        "Six strings and a low root give rock and acoustic rhythm a broad sound in any key. "
        "The full barre takes sustained pressure, and the wide register can crowd a busy arrangement.",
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
        "The low root supports a full minor sound for rock rhythm and arpeggios. "
        "The barre sounds the minor third on string 3, which can disappear if that part of the index lifts.",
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
        "The ring-finger mini-barre makes a compact movable major grip for pop and rock rhythm. "
        "The high string is muted, so the shape gives up a higher melody note.",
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
        "The two-string barre and bright register suit syncopated pop or reggae upstrokes. "
        "You give up the deep bass of a full barre shape, and a wide stroke can catch the two low strings.",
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
        "The fifth-string root lets you reach nearby major and minor barre chords across the neck in pop or rock. "
        "The five-string barre and three separate fingertips make quick changes demanding.",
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
        "The low root and high triad leave a gap in the middle for a clear bass-and-chord fingerpicking pattern. "
        "For strumming, both skipped strings inside the grip need reliable muting.",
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
        "All four chord tones sit on adjacent strings, giving blues and jazz comping a clear, compact sound. "
        "Each note uses a separate finger, and both outside strings need to stay quiet.",
    ),
    Shape(
        "diminished",
        5,
        "x0121x",
        "-1243-",
        "Four-string diminished triad",
        DIM_AUG,
        "Mute the outside strings and pick each inner string to check it.",
        "The four adjacent strings give a doubled root enough presence for a quick passing chord. "
        "The one-finger-per-note grip can feel crowded when you move through a turnaround at tempo.",
    ),
    Shape(
        "augmented",
        5,
        "x0322x",
        "-1423-",
        "Four-string augmented triad",
        DIM_AUG,
        "Keep the two fingers on the same fret staggered so each string rings.",
        "The clustered upper notes keep the raised fifth audible in a chromatic turnaround or picked line. "
        "Four fingertips and a three-fret reach can slow down the change near the nut.",
    ),
    Shape(
        "dominant ninth",
        5,
        "x10111",
        "-21333",
        "Root on string 5 · ninth",
        EXTENDED,
        "Bar the top three strings with the ring finger and mute string 6.",
        "The ring-finger barre packs the full ninth chord into a grip that works for short funk and electric-blues hits. "
        "Rolling the ring finger unevenly can mute the ninth on the B string.",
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
        "The grip gives jazz or neo-soul comping a defined bass and the full minor-ninth sound. "
        "The index reaches back from the mini-barre, and uneven barre pressure can lose the ninth on the B string.",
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
        "The seventh and ninth both ring in this movable grip for mellow jazz and neo-soul comping. "
        "The little finger has to reach over the mini-barre without choking either of the two high strings.",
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
    "The open bass strings give metal riffs a low pedal chord and free your fretting hand for fills. "
    "Short, precise stops need deliberate muting because all three notes are open.",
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
