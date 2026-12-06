"""Build note questions from a tuning and a selectable learning region."""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import StrEnum

from .music import FRETS, NATURAL, STRINGS, Position, Tuning, positions


class Kind(StrEnum):
    IDENTIFY = "Identify the note"
    LOCATE = "Find a note on a string"
    PITCH = "Find a pitch anywhere"
    EVERY = "Find all occurrences"
    ADJACENT = "Same pitch on an adjacent string"
    OCTAVE = "Octave up"
    SEMITONE = "Semitone up"
    FIFTH = "Perfect fifth up"


RELATIVE = {Kind.ADJACENT: 0, Kind.OCTAVE: 12, Kind.SEMITONE: 1, Kind.FIFTH: 7}


@dataclass(frozen=True)
class Config:
    strings: tuple[int, ...] = STRINGS
    minimum: int = 0
    maximum: int = 5
    notes: str = "Natural"
    specific: frozenset[int] = frozenset()
    include_open: bool = True
    require_octave: bool = False
    alternatives: bool = True
    hand: int | None = None
    size: int = 12
    limit: int = 0
    order: str = "Adaptive"
    kinds: tuple[Kind, ...] = (Kind.IDENTIFY, Kind.LOCATE)

    @property
    def allowed(self) -> tuple[Position, ...]:
        minimum = self.minimum if self.include_open else max(1, self.minimum)
        return positions(self.strings, minimum, self.maximum)


BASIC = Config()
STAGES = {
    "Open strings": replace(BASIC, maximum=0),
    "Low E string · natural notes": replace(BASIC, strings=(6,), maximum=12),
    "A string · natural notes": replace(BASIC, strings=(5,), maximum=12),
    "Frets 0–5 · natural notes": BASIC,
    "Frets 0–5 · chromatic": replace(BASIC, notes="Chromatic"),
    "Frets 0–12 · chromatic": replace(BASIC, maximum=12, notes="Chromatic"),
    "Octaves and repeated notes": replace(
        BASIC, maximum=17, notes="Chromatic", kinds=(Kind.OCTAVE, Kind.ADJACENT, Kind.EVERY)
    ),
    "Entire fretboard": replace(
        BASIC,
        maximum=FRETS,
        notes="Chromatic",
        kinds=(Kind.IDENTIFY, Kind.LOCATE, Kind.PITCH, Kind.EVERY),
    ),
    "Intervals and navigation": replace(BASIC, maximum=FRETS, notes="Chromatic", kinds=tuple(RELATIVE)),
}


@dataclass(frozen=True)
class Card:
    kind: Kind
    prompt: str
    answer: tuple[Position, ...]
    pitch: int
    source: Position | None = None
    octave: bool = False

    @property
    def key(self) -> str:
        # Distinguish exact-pitch recognition and questions with a narrower answer set.
        answers = ",".join(f"{p.string}.{p.fret}" for p in self.answer)
        origin = "" if self.source is None else f"{self.source.string}.{self.source.fret}"
        return f"{self.kind.name}:{int(self.octave)}:{origin}:{answers}"

    @property
    def skill(self) -> str:
        if self.kind == Kind.IDENTIFY:
            return "Identification"
        if self.kind in RELATIVE:
            return "Intervals"
        return "Location recall"


def generate(tuning: Tuning, config: Config) -> tuple[Card, ...]:
    allowed = config.allowed
    naturals = set(NATURAL.values())

    def include(pitch: int) -> bool:
        pc = pitch % 12
        if config.specific and pc not in config.specific:
            return False
        return config.notes == "Chromatic" or ((pc in naturals) == (config.notes == "Natural"))

    def matching(pitch: int, exact: bool) -> tuple[Position, ...]:
        return tuple(
            pos
            for pos in allowed
            if (tuning.pitch(pos) == pitch if exact else tuning.pitch(pos) % 12 == pitch % 12)
        )

    def instruction(matches: tuple[Position, ...], pos: Position) -> str:
        if len(matches) > 1 and not config.alternatives:
            return f" Use string {pos.string}, fret {pos.fret}."
        return ""

    eligible = tuple(pos for pos in allowed if include(tuning.pitch(pos)))
    cards: dict[str, Card] = {}

    def add(card: Card) -> None:
        cards.setdefault(card.key, card)

    for kind in config.kinds:
        if kind == Kind.EVERY:
            low = config.minimum if config.include_open else max(1, config.minimum)
            for pc in sorted({tuning.pitch(pos) % 12 for pos in eligible}):
                prompt = (
                    f"Find every {tuning.name_of(pc, False)} between frets {low} and {config.maximum}."
                )
                add(Card(kind, prompt, matching(pc, False), pc))
            continue
        if kind == Kind.PITCH:
            for pitch in sorted({tuning.pitch(pos) for pos in eligible}):
                matches = matching(pitch, True)
                extra = instruction(matches, matches[0])
                answer = matches if config.alternatives else matches[:1]
                add(Card(kind, f"Play {tuning.name_of(pitch)}.{extra}", answer, pitch, octave=True))
            continue
        for pos in eligible if kind not in RELATIVE else allowed:
            pitch = tuning.pitch(pos)
            if kind == Kind.IDENTIFY:
                label = " and octave" if config.require_octave else ""
                prompt = f"Name the note{label} on string {pos.string}, fret {pos.fret}."
                add(Card(kind, prompt, (pos,), pitch, pos, octave=config.require_octave))
            elif kind == Kind.LOCATE:
                matches = tuple(
                    p for p in matching(pitch, config.require_octave) if p.string == pos.string
                )
                string = tuning.string_name(pos.string, False)
                label = tuning.name_of(pitch, config.require_octave)
                extra = (
                    " Use the lowest matching fret in this range."
                    if len(matches) > 1 and not config.alternatives
                    else ""
                )
                add(
                    Card(
                        kind,
                        f"Play {label} on string {pos.string} ({string}).{extra}",
                        matches if config.alternatives else matches[:1],
                        pitch,
                        octave=config.require_octave,
                    )
                )
            else:
                target = pitch + RELATIVE[kind]
                if not include(target):
                    continue
                matches = matching(target, True)
                if kind == Kind.ADJACENT:
                    matches = tuple(p for p in matches if abs(p.string - pos.string) == 1)
                if not matches:
                    continue
                extra = instruction(matches, matches[0])
                prompt = {
                    Kind.ADJACENT: "Find the same pitch on an adjacent string.",
                    Kind.OCTAVE: "Find the note one octave higher.",
                    Kind.SEMITONE: "Find the note one semitone higher.",
                    Kind.FIFTH: "Find the note a perfect fifth higher.",
                }[kind]
                add(
                    Card(
                        kind,
                        prompt + extra,
                        matches if config.alternatives else matches[:1],
                        target,
                        pos,
                        octave=True,
                    )
                )
    return tuple(cards.values())


def hand_finger(position: Position, hand_at: int | None) -> str:
    if position.fret == 0:
        return "O"
    if hand_at is not None and 0 <= position.fret - hand_at < 4:
        return str(position.fret - hand_at + 1)
    return ""
