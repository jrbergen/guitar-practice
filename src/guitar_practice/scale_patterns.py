"""Playable, ascending scale patterns for the current tuning."""

from __future__ import annotations

from dataclasses import dataclass

from .music import FLATS, FRETS, SCALES, SHARPS, STRINGS, Position, Tuning, degree_name

SCALE_DEGREES = {
    "Major": "1 2 3 4 5 6 7",
    "Natural minor": "1 2 ♭3 4 5 ♭6 ♭7",
    "Major pentatonic": "1 2 3 5 6",
    "Minor pentatonic": "1 ♭3 4 5 ♭7",
    "Blues": "1 ♭3 4 ♭5 5 ♭7",
    "Dorian": "1 2 ♭3 4 5 6 ♭7",
    "Mixolydian": "1 2 3 4 5 6 ♭7",
    "Chromatic": "1 ♭2 2 ♭3 3 4 ♯4 5 ♭6 6 ♭7 7",
}


@dataclass(frozen=True)
class ScalePattern:
    name: str
    octaves: int
    path: tuple[Position, ...]

    @property
    def start(self) -> Position:
        return self.path[0]

    @property
    def key(self) -> str:
        return f"scale:{self.name}:{self.start.string}:{self.start.fret}:{self.octaves}"

    @property
    def degrees(self) -> tuple[str, ...]:
        return tuple(SCALE_DEGREES[self.name].split()) * self.octaves + ("1",)

    def note_names(self, tuning: Tuning) -> tuple[str, ...]:
        midi = tuning.pitch(self.start)
        intervals = SCALES[self.name]
        spelling = SCALE_DEGREES[self.name].split()

        def notes(root: str) -> tuple[str, ...]:
            return tuple(
                degree_name(root, interval, int(degree[-1]))
                for interval, degree in zip(intervals, spelling, strict=True)
            )

        # Pick the simpler spelling of enharmonic keys, preferring the tuning's spelling on ties.
        roots = dict.fromkeys((tuning.name_of(midi, False), SHARPS[midi % 12], FLATS[midi % 12]))
        names = min(map(notes, roots), key=lambda names: sum(len(note) - 1 for note in names))
        return names * self.octaves + (names[0],)


def scale_pattern(tuning: Tuning, name: str, start: Position, octaves: int) -> ScalePattern | None:
    """Find a bass-to-treble path, favouring the hand position around the starting fret."""
    root = tuning.pitch(start)
    intervals = tuple(offset + 12 * octave for octave in range(octaves) for offset in SCALES[name])
    paths = {start: (0, (start,))}
    for offset in (*intervals[1:], 12 * octaves):
        target = root + offset
        next_paths: dict[Position, tuple[int, tuple[Position, ...]]] = {}
        for string in STRINGS:
            fret = target - tuning.pitch(Position(string, 0))
            if not 0 <= fret <= FRETS:
                continue
            pos = Position(string, fret)
            outside_hand = max(0, start.fret - 1 - fret, fret - start.fret - 3)
            for previous, (cost, path) in paths.items():
                if string > previous.string:
                    continue
                skip = max(0, previous.string - string - 1)
                step = cost + 6 * outside_hand + abs(fret - start.fret) + abs(fret - previous.fret)
                step += 4 * skip
                if pos not in next_paths or step < next_paths[pos][0]:
                    next_paths[pos] = (step, (*path, pos))
        if not next_paths:
            return None
        paths = next_paths
    _, path = min(paths.values(), key=lambda entry: entry[0])
    return ScalePattern(name, octaves, path)
