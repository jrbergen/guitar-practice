"""Metronome sounds and standalone tempo controls."""

from __future__ import annotations

from math import sin, tau
from pathlib import Path
from struct import pack
from tempfile import TemporaryDirectory
import wave

from PySide6.QtCore import QTimer, Qt, QUrl
from PySide6.QtGui import QHideEvent, QMouseEvent
from PySide6.QtMultimedia import QMediaDevices, QSoundEffect
from PySide6.QtWidgets import QFormLayout, QSlider, QStyle, QStyleOptionSlider, QWidget

from .drum_audio import DrumPlayback
from .drum_beats import DRUM_BEATS, DrumBeat
from .widgets import Page, button, combo, label, panel, row

TONES = (("Low", 440), ("Medium", 880), ("High", 1320))


class Metronome:
    def __init__(self, parent: QWidget, frequencies: tuple[int, ...] = (880, 1320)) -> None:
        self.directory = TemporaryDirectory(prefix="guitar-click-")
        self.sounds: list[QSoundEffect] = []
        for i, hz in enumerate(frequencies):
            file = Path(self.directory.name) / f"beat-{i}.wav"
            rate = 48000
            samples = round(rate * 0.11)
            frames = b"".join(
                pack("<h", int(21000 * sin(tau * hz * t / rate) * (1 - t / samples) ** 2))
                for t in range(samples)
            )
            with wave.open(str(file), "wb") as audio:
                audio.setparams((1, 2, rate, 0, "NONE", "not compressed"))
                audio.writeframes(frames)
            sound = QSoundEffect(parent)
            sound.setSource(QUrl.fromLocalFile(str(file)))
            sound.setVolume(0.65)
            self.sounds.append(sound)

    def play(self, tone: int) -> None:
        self.sounds[tone].play()

    def stop(self) -> None:
        for sound in self.sounds:
            sound.stop()

    def status_message(self) -> str:
        if QMediaDevices.defaultAudioOutput().isNull():
            return "The metronome has no audio output device."
        states = {sound.status() for sound in self.sounds}
        if QSoundEffect.Status.Error in states:
            return "The metronome couldn't load its sounds."
        if QSoundEffect.Status.Loading in states:
            return "Loading the metronome…"
        return ""


class TempoSlider(QSlider):
    def __init__(self) -> None:
        super().__init__(Qt.Orientation.Horizontal)
        self.setRange(10, 300)
        self.setSingleStep(1)
        self.setValue(120)
        self.setMinimumWidth(460)
        self.setAccessibleName("Tempo in beats per minute")

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return

        option = QStyleOptionSlider()
        self.initStyleOption(option)
        style = self.style()
        handle = style.subControlRect(
            QStyle.ComplexControl.CC_Slider, option, QStyle.SubControl.SC_SliderHandle, self
        )
        pointer = event.position().toPoint()
        if handle.contains(pointer):
            super().mousePressEvent(event)
            return

        groove = style.subControlRect(
            QStyle.ComplexControl.CC_Slider, option, QStyle.SubControl.SC_SliderGroove, self
        )
        start = groove.left() + (handle.width() - 1) // 2
        span = groove.width() - handle.width()
        value = QStyle.sliderValueFromPosition(
            self.minimum(), self.maximum(), pointer.x() - start, span, option.upsideDown
        )
        self.setValue(value)
        event.accept()


class MetronomePage(Page):
    def __init__(self) -> None:
        super().__init__()
        self.click: Metronome | None = None
        self.drums: DrumPlayback | None = None
        self.playing = False
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self.play_beat)

        controls, layout = panel()
        self.content.addWidget(controls)
        self.tempo = TempoSlider()
        tempo_caption = label("&Tempo")
        tempo_caption.setBuddy(self.tempo)
        self.tempo_value = label(style="section")
        tempo_heading = row(tempo_caption)
        tempo_heading.addStretch()
        tempo_heading.addWidget(self.tempo_value)
        layout.addLayout(tempo_heading)
        layout.addWidget(self.tempo)

        self.tone_index = 1
        self.tone = button(self.tone_text())
        self.tone.setToolTip("Cycle through Low, Medium, and High tones")
        self.tone.clicked.connect(self.cycle_tone)
        layout.addWidget(self.tone, alignment=Qt.AlignmentFlag.AlignLeft)
        self.playback_button = button("Start", True)
        self.playback_button.clicked.connect(self.toggle_playback)
        layout.addWidget(self.playback_button, alignment=Qt.AlignmentFlag.AlignLeft)
        self.status = label(style="status", wrap=True)
        self.status.hide()
        layout.addWidget(self.status)

        beats, beat_layout = panel()
        self.content.addWidget(beats)
        beat_layout.addWidget(label("Beat", "section"))
        beat_form = QFormLayout()
        beat_form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.genre = combo(("Click only", *DRUM_BEATS))
        self.beat = combo(())
        self.beat.setPlaceholderText("Choose a genre")
        beat_form.addRow("&Genre", self.genre)
        beat_form.addRow("&Pattern", self.beat)
        beat_layout.addLayout(beat_form)
        self.genre.currentTextChanged.connect(self.update_genre)
        self.beat.currentIndexChanged.connect(self.update_playback)
        self.tempo.valueChanged.connect(self.update_tempo)
        self.update_genre()
        self.update_tempo(self.tempo.value())
        self.content.addStretch()

    def update_tempo(self, bpm: int) -> None:
        self.tempo_value.setText(f"{bpm} BPM")
        self.timer.setInterval(round(60_000 / bpm))
        pattern = self.beat.currentData()
        if self.playing and self.drums is not None and pattern is not None:
            self.drums.play(pattern, bpm, delay_ms=150)

    def update_genre(self, genre: str = "Click only") -> None:
        patterns = DRUM_BEATS.get(genre, ())
        self.beat.blockSignals(True)
        self.beat.clear()
        for pattern in patterns:
            self.beat.addItem(f"{pattern.name} · {pattern.meter}", pattern)
        self.beat.setCurrentIndex(0 if patterns else -1)
        self.beat.blockSignals(False)
        self.beat.setEnabled(bool(patterns))
        self.tone.setEnabled(not patterns)
        self.update_playback()

    def update_playback(self) -> None:
        if not self.playing:
            return
        pattern = self.beat.currentData()
        if pattern is None:
            self.start_click()
        else:
            self.start_drums(pattern)
        self.update_audio_status()

    def tone_text(self) -> str:
        name, _ = TONES[self.tone_index]
        return f"Tone · {name}"

    def cycle_tone(self) -> None:
        self.tone_index = (self.tone_index + 1) % len(TONES)
        self.tone.setText(self.tone_text())

    def toggle_playback(self) -> None:
        if self.playing:
            self.stop()
        else:
            self.playing = True
            self.playback_button.setText("Stop")
            self.update_playback()

    def start_click(self) -> None:
        if self.drums is not None:
            self.drums.stop()
        if self.click is None:
            self.click = Metronome(self, tuple(frequency for _, frequency in TONES))
            for sound in self.click.sounds:
                sound.statusChanged.connect(self.update_audio_status)
        self.timer.start()
        self.play_beat()

    def start_drums(self, pattern: DrumBeat) -> None:
        self.timer.stop()
        if self.click is not None:
            self.click.stop()
        if self.drums is None:
            self.drums = DrumPlayback(self)
            self.drums.status_changed.connect(self.update_audio_status)
        self.drums.play(pattern, self.tempo.value())

    def play_beat(self) -> None:
        if self.click is not None:
            self.click.play(self.tone_index)

    def update_audio_status(self) -> None:
        message = ""
        if self.playing:
            audio = self.click if self.beat.currentData() is None else self.drums
            if audio is not None:
                message = audio.status_message()
        self.status.setText(message)
        self.status.setVisible(bool(message))

    def stop(self) -> None:
        self.playing = False
        self.timer.stop()
        if self.click is not None:
            self.click.stop()
        if self.drums is not None:
            self.drums.stop()
        self.playback_button.setText("Start")
        self.update_audio_status()

    def hideEvent(self, event: QHideEvent) -> None:
        if self.playing:
            self.stop()
        super().hideEvent(event)
