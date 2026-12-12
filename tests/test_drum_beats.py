from array import array
from hashlib import sha256
from io import BytesIO
from sys import byteorder
import wave

from guitar_practice.drum_audio import PEAK_LEVEL, SAMPLE_RATE, load_hit, render_loop
from guitar_practice.drum_beats import DRUM_BEATS


def test_catalog_has_all_genres_and_unique_playable_patterns():
    assert {genre: len(beats) for genre, beats in DRUM_BEATS.items()} == {
        "Rock": 8, "Punk": 9, "Metal": 8, "Prog metal": 10, "Pop": 4, "Country": 5,
    }
    assert {genre: {beat.meter for beat in beats} for genre, beats in DRUM_BEATS.items()} == {
        "Rock": {"3/4", "4/4", "5/4", "6/8"},
        "Punk": {"2/4", "3/4", "4/4", "6/8", "7/8"},
        "Metal": {"4/4", "6/8", "7/8", "12/8"},
        "Prog metal": {"4/4", "5/4", "5/8", "7/8", "9/8", "11/8", "13/8", "15/16", "7/8 + 4/4"},
        "Pop": {"3/4", "4/4", "6/8"},
        "Country": {"2/4", "3/4", "4/4", "6/8"},
    }
    signatures = set()
    for beats in DRUM_BEATS.values():
        for beat in beats:
            assert {"kick", "snare"} <= {voice for _, voice, _ in beat.hits}
            audio = render_loop(beat, 123)
            with wave.open(BytesIO(audio)) as loop:
                assert loop.getparams()[:4] == (
                    2, 2, SAMPLE_RATE, round(beat.steps * SAMPLE_RATE * 60 / (123 * beat.subdivisions)),
                )
                samples = array("h", loop.readframes(loop.getnframes()))
            if byteorder == "big":
                samples.byteswap()
            assert 5000 < max(samples) <= 30000
            assert -30000 <= min(samples) < -5000
            signatures.add(sha256(audio).digest())
    assert len(signatures) == 44


def test_d_beat_has_offbeat_snares_and_split_kicks():
    beat = next(beat for beat in DRUM_BEATS["Punk"] if beat.name == "Hardcore D-Beat")
    assert [step for step, voice, _ in beat.hits if voice == "snare"] == [2, 6, 10, 14]
    assert [step for step, voice, _ in beat.hits if voice == "kick"] == [0, 3, 5, 8, 11, 13]


def test_alternating_meter_has_downbeats_at_both_barlines():
    beat = next(beat for beat in DRUM_BEATS["Prog metal"] if beat.meter == "7/8 + 4/4")
    assert beat.steps == 14 + 16
    assert [step for step, voice, _ in beat.hits if voice == "crash"] == [0, 14]


def test_all_drum_takes_have_distinct_recordings():
    for voice in PEAK_LEVEL:
        assert load_hit(voice, 1) != load_hit(voice, 2)
