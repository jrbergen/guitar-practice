"""Short style and harmony notes for the chord library."""

from .chords import Chord
from .music import KEY_NAMES, degree_name


_FEATURED = {
    "C": "C major is common in pop and acoustic folk. Try C–G–Am–F for a four-chord pop progression.",
    "G": "G–C–D is a familiar pattern in folk, country, and rock. Add Em for another color in the same key.",
    "D": "D major's bright open-position sound suits folk and rock. Try moving between D, G, and A.",
    "A": "A, D, and E form the backbone of many blues-rock and country rhythms in A.",
    "E": (
        "E major is a natural home chord for blues and rock guitar. In standard tuning, the open low E "
        "can ring under fills and chord changes."
    ),
    "F": "In pop songs in C, F is the IV chord. Try C–F–G–C to hear how it leads into and out of the dominant.",
    "Am": "A minor is common in pop and acoustic rock. Am–F–C–G uses the same chords as C–G–Am–F.",
    "Em": "E minor anchors many rock and metal riffs. In standard tuning, its open low E also makes a resonant drone.",
    "D5": (
        "D5 is a power chord used in rock and metal riffs. In Drop D, the three lowest open strings "
        "already sound D5."
    ),
    "E5": (
        "E5 is a power chord built from E and B, often used in hard rock and metal. In standard tuning, "
        "the open low E works well as a repeated note between chord hits."
    ),
    "E7": (
        "E7 anchors the classic 12-bar blues in E alongside A7 and B7. In standard tuning, the open D "
        "provides the minor seventh in an open E7."
    ),
    "Cadd9": (
        "Cadd9 is popular in acoustic pop and rock. Try it after four-finger G and listen to the high D "
        "and G that can ring through both shapes."
    ),
}

_BY_QUALITY = {
    "major": (
        "Major triads anchor rock, folk, and pop rhythm. Try {symbol}–{fourth}–{fifth}–{symbol} "
        "to hear the main three chords in {root} major."
    ),
    "minor": (
        "Minor triads are common in pop, rock, and metal. The minor third {tones[degree♭3]} gives {symbol} "
        "its minor sound."
    ),
    "power": (
        "{symbol} is a power chord built from {root} and {tones[degree5]}, often with the root doubled. "
        "Punk, hard rock, and metal use it in distorted riffs."
    ),
    "major seventh": (
        "Major sevenths give jazz, soul, and indie pop a soft color. In {symbol}, the note {tones[degree7]} "
        "sits a semitone below the next {root}."
    ),
    "minor seventh": (
        "Minor sevenths are common in funk, soul, and jazz. Try {symbol}–{fourth}7–{tones[degree♭7]} "
        "for a jazz ii–V–I in {tones[degree♭7]} major."
    ),
    "dominant seventh": (
        "Dominant sevenths are staples of blues and jazz. {symbol} can act as a home chord in a blues "
        "in {root}, or lead into {fourth} in a progression."
    ),
    "suspended second": (
        "Acoustic pop, indie rock, and progressive metal use sus2 chords for an open sound. "
        "In {symbol}, {tones[degree2]} takes the place of the third."
    ),
    "suspended fourth": (
        "Rock and pop often move from {symbol} to {root} major. Listen for the fourth {tones[degree4]} "
        "falling a semitone to {major_third}."
    ),
    "add ninth": (
        "Add9 chords bring a ringing sound to acoustic rock and pop. {symbol} combines a major triad "
        "with its ninth, {tones[degree9]}."
    ),
    "diminished": (
        "Diminished triads add tension in jazz and classical harmony. Try resolving {symbol} "
        "up a semitone to {up_semitone}."
    ),
    "augmented": (
        "Augmented triads add tension in jazz, classic pop, and film music. Moving {tones[degree♯5]} "
        "up a semitone to {sixth} gives the notes of {sixth} minor."
    ),
    "dominant ninth": (
        "Dominant ninths are common in funk and electric blues. {tones[degree9]} adds color to the dominant "
        "seventh sound. Try {symbol} before {fourth}."
    ),
    "minor ninth": (
        "Minor ninths add depth to jazz, neo-soul, and R&B. In {symbol}, {tones[degree9]} extends "
        "the minor seventh sound."
    ),
    "major ninth": (
        "Major ninths appear in jazz, neo-soul, and atmospheric pop. In {symbol}, the major seventh "
        "{tones[degree7]} and ninth {tones[degree9]} frame the next {root}."
    ),
}


def describe_chord(chord: Chord) -> str:
    symbol = chord.symbol
    if chord.bass is not None:
        base = symbol.split("/", 1)[0]
        bass = chord.tone_name(chord.bass)
        return (
            f"{symbol} puts {bass} in the bass while keeping the notes of {base}. "
            "Pop and folk guitarists use inversions like this to make the bass line flow between chords."
        )
    if symbol in _FEATURED:
        return _FEATURED[symbol]

    root = chord.root_name
    return _BY_QUALITY[chord.quality].format(
        symbol=symbol,
        root=root,
        tones={
            f"degree{degree}": chord.tone_name(chord.root + interval) for interval, degree in chord.tones
        },
        major_third=degree_name(root, 4, 3),
        fourth=degree_name(root, 5, 4),
        fifth=degree_name(root, 7, 5),
        sixth=degree_name(root, 9, 6),
        up_semitone=KEY_NAMES[(chord.root + 1) % 12],
    )
