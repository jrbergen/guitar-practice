"""Render stereo drum loops from recorded hits at the selected tempo."""

from array import array
from collections import Counter
from concurrent.futures import Future, ThreadPoolExecutor
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from sys import byteorder
from tempfile import TemporaryDirectory
import wave

from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtMultimedia import QMediaDevices, QSoundEffect

from .drum_beats import DrumBeat

SAMPLE_RATE = 44_100
CHANNELS = 2
SAMPLE_DIRECTORY = Path(__file__).with_name("drum_samples")
PEAK_LEVEL = {
    "kick": 0.48, "snare": 0.48, "ghost": 0.32, "rim": 0.29,
    "hat": 0.19, "open_hat": 0.27, "ride": 0.21, "bell": 0.25,
    "crash": 0.29, "high_tom": 0.37, "floor_tom": 0.42,
}
VELOCITY = {"X": 1.0, "x": 0.74, "g": 0.33}
RENDERER = ThreadPoolExecutor(max_workers=1, thread_name_prefix="drum-loop")


@lru_cache(maxsize=len(PEAK_LEVEL) * 2)
def load_hit(voice: str, take: int) -> array:
    with wave.open(str(SAMPLE_DIRECTORY / f"{voice}-{take}.wav"), "rb") as sample:
        if sample.getparams()[:3] != (CHANNELS, 2, SAMPLE_RATE) or not sample.getnframes():
            raise wave.Error(f"Invalid recording for {voice}")
        pcm = array("h", sample.readframes(sample.getnframes()))
    if byteorder == "big":
        pcm.byteswap()
    peak = max(max(pcm, default=0), -min(pcm, default=0))
    if not peak:
        raise wave.Error(f"Empty recording for {voice}")
    gain = PEAK_LEVEL[voice] / peak
    return array("f", (value * gain for value in pcm))


def render_loop(beat: DrumBeat, bpm: int) -> bytes:
    frames_per_step = SAMPLE_RATE * 60 / (bpm * beat.subdivisions)
    frames = round(beat.steps * frames_per_step)
    mix_size = frames * CHANNELS
    mix = array("f", [0]) * mix_size
    takes: Counter[str] = Counter()
    hats = [step for step, voice, _ in beat.hits if voice in ("hat", "open_hat")]
    for step, voice, strength in beat.hits:
        if voice == "snare" and strength == "g":
            voice = "ghost"
        take = takes[voice]
        takes[voice] += 1
        samples = load_hit(voice, 1 + (take + take // 2) % 2)
        position = round(step * frames_per_step) * CHANNELS
        level = VELOCITY[strength]
        length = len(samples)
        if voice == "open_hat":
            next_hat = next((hat for hat in hats if hat > step), hats[0] + beat.steps)
            cutoff = round((next_hat - step) * frames_per_step) * CHANNELS
            length = min(length, cutoff)
            # Close the open hat on the next hat hit, with a short fade to avoid a click.
            if length < len(samples):
                fade = min(length, round(SAMPLE_RATE * 0.008) * CHANNELS)
                for index in range(length - fade, length):
                    sample_gain = level * (length - index) / fade
                    mix[(position + index) % mix_size] += samples[index] * sample_gain
                length -= fade
        for index in range(length):
            # Wrap cymbal and drum tails across the loop boundary.
            mix[(position + index) % mix_size] += samples[index] * level

    peak = max(max(mix), -min(mix), 1.0)
    gain = 30_000 / peak
    pcm = array("h", (int(sample * gain) for sample in mix))
    if byteorder == "big":
        pcm.byteswap()
    output = BytesIO()
    with wave.open(output, "wb") as audio:
        audio.setparams((CHANNELS, 2, SAMPLE_RATE, 0, "NONE", "not compressed"))
        audio.writeframes(pcm.tobytes())
    return output.getvalue()


class DrumPlayback(QObject):
    status_changed = Signal()

    def __init__(self, parent: QObject) -> None:
        super().__init__(parent)
        self.sound = QSoundEffect(self)
        self.sound.setLoopCount(QSoundEffect.Loop.Infinite.value)
        self.sound.setVolume(0.82)
        self.sound.statusChanged.connect(self.status_changed)
        self.directory = TemporaryDirectory(prefix="guitar-drums-", ignore_cleanup_errors=True)
        self.generation = 0
        self.requested: tuple[DrumBeat, int] | None = None
        self.loaded: tuple[DrumBeat, int] | None = None
        self.future: Future[bytes] | None = None
        self.failed = False
        self.delay = QTimer(self, singleShot=True)
        self.delay.timeout.connect(self.begin_render)
        self.poll = QTimer(self, interval=25)
        self.poll.timeout.connect(self.finish_render)

    def play(self, beat: DrumBeat, bpm: int, *, delay_ms: int = 0) -> None:
        self.cancel_render()
        self.requested = (beat, bpm)
        self.failed = False
        if self.requested == self.loaded and self.sound.status() != QSoundEffect.Status.Error:
            if not self.sound.isPlaying():
                self.sound.play()
        elif delay_ms:
            self.delay.start(delay_ms)
        else:
            self.begin_render()
        self.status_changed.emit()

    def begin_render(self) -> None:
        if self.requested is not None:
            self.future = RENDERER.submit(render_loop, *self.requested)
            self.poll.start()

    def finish_render(self) -> None:
        if self.future is None or not self.future.done():
            return
        future = self.future
        self.future = None
        self.poll.stop()
        self.generation += 1
        path = Path(self.directory.name) / f"loop-{self.generation}.wav"
        try:
            path.write_bytes(future.result())
        except (OSError, EOFError, wave.Error):
            self.sound.stop()
            self.failed = True
        else:
            previous = self.sound.source().toLocalFile()
            self.loaded = self.requested
            self.sound.setSource(QUrl.fromLocalFile(str(path)))
            self.sound.play()
            if previous:
                try:
                    Path(previous).unlink(missing_ok=True)
                except PermissionError:
                    # The audio backend may still have the file open on Windows.
                    pass
        self.status_changed.emit()

    def cancel_render(self) -> None:
        self.delay.stop()
        self.poll.stop()
        if self.future is not None:
            self.future.cancel()
            self.future = None

    def stop(self) -> None:
        self.requested = None
        self.cancel_render()
        self.sound.stop()

    def status_message(self) -> str:
        if QMediaDevices.defaultAudioOutput().isNull():
            return "The metronome has no audio output device."
        if self.delay.isActive() or self.future is not None:
            return "Preparing drum beat…"
        if self.failed or self.sound.status() == QSoundEffect.Status.Error:
            return "The metronome couldn't load the drum beat."
        if self.sound.status() == QSoundEffect.Status.Loading:
            return "Loading the drum beat…"
        return ""
