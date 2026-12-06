"""Repertoires for guided practice with tuning-validated voicings."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from .chords import (
    ADD,
    BARRE,
    DIM_AUG,
    EXTENDED,
    OPEN_MAJOR,
    OPEN_MINOR,
    POWER,
    SEVENTH,
    SUSPENDED,
    Chord,
    Voicing,
    grouped_chords,
)
from .music import Tuning


@dataclass(frozen=True)
class ChordSet:
    description: str
    symbols: str = ""
    matches: Callable[[Voicing], bool] | None = None

    def chords(self, tuning: Tuning) -> dict[Chord, tuple[Voicing, ...]]:
        available: dict[Chord, tuple[Voicing, ...]] = {}
        for chord, voicings in grouped_chords(tuning).items():
            matching = tuple(shape for shape in voicings if self.matches is None or self.matches(shape))
            if matching:
                available[chord] = matching
        if not self.symbols:
            return available
        by_symbol = {chord.symbol: chord for chord in available}
        return {
            chord: available[chord]
            for symbol in self.symbols.split()
            if (chord := by_symbol.get(symbol)) is not None
        }


def has_open(shape: Voicing) -> bool:
    return any(stop.fret == 0 for stop in shape.stops)


def barre_width(shape: Voicing) -> int:
    barre = shape.barre
    return barre.low_string - barre.high_string + 1 if barre else 0


def difficulty(shape: Voicing) -> str:
    frets = [pos.fret for pos in shape.played if pos.fret]
    highest = max(frets, default=0)
    if shape.category in (DIM_AUG, EXTENDED) or barre_width(shape) >= 5:
        return "Hard"
    if not shape.barre and highest <= 5 and (has_open(shape) or shape.category == POWER):
        return "Easy"
    return "Medium"


def power_on(string: int) -> Callable[[Voicing], bool]:
    return lambda shape: shape.category == POWER and shape.played[0].string == string


def compact_treble(shape: Voicing) -> bool:
    return tuple(pos.string for pos in shape.played) == (4, 3, 2, 1)


# Genre selections are playable starter repertoires, organized around characteristic sounds.
CHORD_SETS = {
    "Very common": ChordSet(
        "The basic open major and minor shapes.",
        matches=lambda v: v.category in (OPEN_MAJOR, OPEN_MINOR),
    ),
    "Common": ChordSet(
        "Open majors and minors, power chords, sevenths, and suspended shapes.",
        matches=lambda v: has_open(v)
        and v.category in (OPEN_MAJOR, OPEN_MINOR, POWER, SEVENTH, SUSPENDED, ADD),
    ),
    "Easy": ChordSet(
        "Open chords and low-position power chords without barres.",
        matches=lambda v: difficulty(v) == "Easy",
    ),
    "Medium": ChordSet(
        "Short barres, higher positions, and closed chord shapes.",
        matches=lambda v: difficulty(v) == "Medium",
    ),
    "Hard": ChordSet(
        "Full barres, ninths, and diminished and augmented shapes.",
        matches=lambda v: difficulty(v) == "Hard",
    ),
    "Punk": ChordSet("Movable fifths for quick shifts and downstrokes.", "E5 G5 A5 C5 D5 B5 F5"),
    "Progressive metal": ChordSet(
        "Power chords, suspensions, and colorful ninths and altered triads.",
        "E5 D5 F5 B♭5 Em Gm Asus2 Dsus4 Cadd9 Cmaj9 Am9 F♯dim Gaug",
    ),
    "Metal": ChordSet(
        "Heavy fifths and minor chords for riff-based playing.", "E5 F5 F♯5 G5 A5 B♭5 B5 D5 E♭5 Em"
    ),
    "60s rock": ChordSet("Open rhythm chords and bluesy dominants.", "E A D G C Am E7 A7 D7"),
    "70s rock": ChordSet(
        "Open chords, minor barres, and ringing suspensions.", "G D C A E Am Em F Bm Asus2 Dsus4"
    ),
    "Pop": ChordSet("Common major and minor chords for four-chord patterns.", "C G Am F D Em A Bm"),
    "Folk": ChordSet("Ringing open shapes for strumming and fingerpicking.", "G C D Em Am D7 A7"),
    "Country": ChordSet("Open major chords and dominant turnarounds.", "G C D D7 A E E7 A7"),
    "Blues": ChordSet("Dominant sevenths and ninths for blues rhythm.", "E7 A7 D7 G7 C7 E9 A9 D9"),
    "Jazz blues": ChordSet(
        "Dominant colors and minor chords for jazz blues.", "F7 B♭7 E♭7 C7 F9 B♭9 Cm9 Gm9"
    ),
    "Jazz": ChordSet(
        "Sevenths and ninths for major and minor harmony.",
        "Cmaj7 Am7 Em7 Dm9 G7 Cmaj9 Amaj7 Am9 Bdim A9",
    ),
    "Funk": ChordSet(
        "Dominant ninths and minor sevenths for muted rhythm chops.", "E9 A9 D9 G9 C9 B♭9 Am7 Em7"
    ),
    "Soul": ChordSet(
        "Warm major sevenths and smooth dominant movement.", "Cmaj7 Amaj7 Am7 Em7 Dm9 G7 E7 Cmaj9"
    ),
    "R&B": ChordSet(
        "Minor sevenths, minor ninths, and soft major colors.", "Am7 Em7 Dm9 Am9 Cmaj7 Amaj7 Cmaj9 E9"
    ),
    "Reggae": ChordSet(
        "Compact shapes on the top four strings for short upstrokes.", "A D E C G F Dm", compact_treble
    ),
    "Grunge": ChordSet(
        "Biting power chords alongside open minors and suspensions.",
        "E5 F5 G5 A5 B♭5 D5 Em Am Dsus4 Cadd9",
    ),
    "Alternative rock": ChordSet(
        "Open colors and minor shapes for contrasting textures.", "Em Cadd9 Asus2 Dsus4 G Am Em7 Cmaj7"
    ),
    "Classic hard rock": ChordSet(
        "Open major shapes and their power-chord neighbors.", "A5 E5 D5 G5 C5 A D E G"
    ),
    "Doom metal": ChordSet("Low fifths and dark minor shapes.", "D5 E♭5 E5 F5 F♯5 A♭5 B♭5 Dm Em Gm"),
    "Thrash metal": ChordSet(
        "Sixth-string power chords for quick chromatic movement.",
        "E5 F5 F♯5 G5 A♭5 A5 B♭5 B5 D5",
        power_on(6),
    ),
    "Indie rock": ChordSet(
        "Major sevenths, suspensions, and open-string colors.",
        "Cmaj7 Amaj7 Asus2 Dsus4 Cadd9 Am7 Em7 G D",
    ),
    "Acoustic rock": ChordSet(
        "Ringing open chords and common embellishments.", "G Cadd9 Dsus4 Em7 Asus2 Am C D"
    ),
    "Open major shapes": ChordSet(
        "Major chords with open strings.", matches=lambda v: v.category == OPEN_MAJOR
    ),
    "Open minor & minor sevenths": ChordSet(
        "First-position minor chords and their seventh colors.",
        matches=lambda v: has_open(v) and v.chord.quality in ("minor", "minor seventh"),
    ),
    "Open sevenths": ChordSet(
        "Open dominant, major, and minor seventh chords.",
        matches=lambda v: has_open(v) and v.category == SEVENTH,
    ),
    "Open color chords": ChordSet(
        "Open sevenths, suspended chords, and added notes.",
        matches=lambda v: has_open(v) and v.category in (SEVENTH, SUSPENDED, ADD),
    ),
    "Full barre chords": ChordSet(
        "Movable major and minor barres spanning five or six strings.",
        matches=lambda v: v.category == BARRE and barre_width(v) >= 5,
    ),
    "Mini-barres": ChordSet(
        "Short barres spanning two or three strings.", matches=lambda v: 2 <= barre_width(v) <= 3
    ),
    "Power chords on string 6": ChordSet(
        "Fifths with the bass note on the sixth string.", matches=power_on(6)
    ),
    "Power chords on string 5": ChordSet(
        "Fifths with the bass note on the fifth string.", matches=power_on(5)
    ),
    "Sevenths and ninths": ChordSet(
        "Extended harmony with dominant, major, and minor colors.",
        matches=lambda v: v.category in (SEVENTH, EXTENDED),
    ),
    "Diminished & augmented": ChordSet(
        "Tension-producing altered triads.", matches=lambda v: v.category == DIM_AUG
    ),
    "Four-string treble chords": ChordSet("Shapes using strings 4 through 1.", matches=compact_treble),
    "G major family": ChordSet("The diatonic chords of G major.", "G Am Bm C D Em F♯dim"),
    "A minor family": ChordSet("The diatonic chords of A natural minor.", "Am Bdim C Dm Em F G"),
}
