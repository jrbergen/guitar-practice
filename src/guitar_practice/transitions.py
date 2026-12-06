"""Timed chord progressions and separate directed-transition ratings."""

from __future__ import annotations

from dataclasses import dataclass
from math import sin, tau
import re
from struct import pack
from tempfile import TemporaryDirectory
from time import monotonic
import wave
from pathlib import Path

from PySide6.QtCore import QTimer, Qt, QUrl
from PySide6.QtMultimedia import QMediaDevices, QSoundEffect
from PySide6.QtWidgets import QFormLayout, QLineEdit, QVBoxLayout, QWidget

from .chords import Chord, Voicing, grouped_chords
from .fretboard import CHORD_LEGEND, FretboardView
from .music import FLATS, SHARPS
from .learning import Rating
from .practice import RATINGS, RATING_HINTS, shortcut
from .store import Attempt, Store
from .widgets import (
    BoardOptions,
    Page,
    Preferences,
    button,
    check,
    combo,
    focus_shape,
    label,
    panel,
    row,
    spin,
)

PRESETS = {
    "E → A": "E A",
    "Am → C → G → D": "Am C G D",
    "E5 → G5 → A5": "E5 G5 A5",
    "Movable barre chords · F → Gm → B♭": "F Gm B♭",
}
REVIEW = "Review a difficult transition"


@dataclass(frozen=True)
class Pair:
    before: Voicing
    after: Voicing

    @property
    def key(self) -> str:
        return f"transition:{self.before.key}>{self.after.key}"

    @property
    def label(self) -> str:
        return f"{self.before.chord.symbol} → {self.after.chord.symbol}"


class Metronome:
    def __init__(self, parent: QWidget) -> None:
        self.directory = TemporaryDirectory(prefix="guitar-click-")
        self.sounds: list[QSoundEffect] = []
        for i, hz in enumerate((880, 1320)):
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

    def play(self, accent: bool) -> None:
        self.sounds[int(accent)].play()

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


def normalized(symbol: str) -> str:
    return symbol.replace("#", "♯").replace("♭", "b").casefold()


def resolve(symbols: list[str], shapes: dict[Chord, tuple[Voicing, ...]]) -> list[Chord]:
    lookup = {}
    for chord in shapes:
        for root in (chord.root_name, SHARPS[chord.root], FLATS[chord.root]):
            name = chord.symbol.replace(chord.root_name, root, 1)
            lookup[normalized(name)] = chord
    resolved = []
    for symbol in symbols:
        if normalized(symbol) not in lookup:
            raise ValueError(
                f"{symbol} has no supported voicing in this tuning. Choose a chord from the library."
            )
        resolved.append(lookup[normalized(symbol)])
    return resolved


class Transitions(Page):
    def __init__(self, store: Store) -> None:
        super().__init__()
        self.store = store
        self.settings = Preferences()
        self.shapes: list[Voicing] = []
        self.pairs: list[Pair] = []
        self.rated: list[Attempt] = []
        self.started: float | None = None
        self.active_seconds = 0.0
        self.paused: float | None = None
        self.last_beat = -1
        self.click: Metronome | None = None
        self.setup, setup = panel()
        self.content.addWidget(self.setup)
        form = QFormLayout()
        self.preset = combo((*PRESETS, REVIEW, "Custom"))
        self.sequence = QLineEdit(PRESETS[self.preset.currentText()])
        self.sequence.setPlaceholderText("For example E5 G5 A5")
        self.tempo = spin(28, 240, 72, " BPM")
        self.hold = spin(1, 16, 4)
        self.gap = spin(0, 8, 0)
        self.repeat = spin(1, 30, 3)
        self.metronome = check("Play the metronome")
        for name, widget in (
            ("Progression", self.preset),
            ("Chord symbols", self.sequence),
            ("Tempo", self.tempo),
            ("Beats to play each chord", self.hold),
            ("Beats to change chords", self.gap),
            ("Progression repeats", self.repeat),
        ):
            form.addRow(name, widget)
        setup.addLayout(form)
        setup.addWidget(self.metronome)
        self.start_button = button("Start progression", True)
        start_row = row(self.start_button)
        start_row.addStretch()
        setup.addLayout(start_row)
        self.status = label(style="status", wrap=True)
        self.content.addWidget(self.status)
        self.preset.currentTextChanged.connect(self.apply_preset)
        self.sequence.textEdited.connect(lambda: self.preset.setCurrentText("Custom"))
        saved = self.store.get("transition_round")
        if isinstance(saved, list) and len(saved) == 7:
            preset, text, tempo, hold, gap, repeat, metronome = saved
            self.preset.setCurrentText(preset)
            self.sequence.setText(text)
            self.tempo.setValue(tempo)
            self.hold.setValue(hold)
            self.gap.setValue(gap)
            self.repeat.setValue(repeat)
            self.metronome.setChecked(metronome)
        self.session = QWidget()
        self.session.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.content.addWidget(self.session)
        session = QVBoxLayout(self.session)
        session.setContentsMargins(0, 0, 0, 0)
        self.counter = label(style="muted")
        self.play_button = button("Start", True)
        self.pause_button = button("Pause")
        self.stop_button = button("End set")
        top = row(self.counter)
        top.addStretch()
        top.addWidget(self.pause_button)
        top.addWidget(self.stop_button)
        session.addLayout(top)
        self.title = label(style="question", wrap=True)
        self.detail = label(style="muted", wrap=True)
        self.audio_status = label(style="status", wrap=True)
        session.addWidget(self.title)
        session.addWidget(self.detail)
        session.addWidget(self.audio_status)
        ready_actions = row(self.play_button)
        ready_actions.addStretch()
        session.addLayout(ready_actions)
        self.beats = label(style="metric")
        session.addWidget(self.beats)
        self.board_view = FretboardView(CHORD_LEGEND)
        self.board = self.board_view.board
        self.options = BoardOptions(self.board, note_layers=False)
        session.addWidget(self.options)
        session.addWidget(self.board_view)
        self.rate_box = QWidget()
        rating_row = row()
        self.rate_box.setLayout(rating_row)
        self.rating_keys = []
        for rating, name, hint in zip(Rating, RATINGS, RATING_HINTS, strict=True):
            control = button(f"{rating.value}  {name}", rating == Rating.GOOD)
            control.setToolTip(hint)
            control.clicked.connect(lambda checked=False, answer=rating: self.rate(answer))
            self.rating_keys.append(
                shortcut(self.session, str(rating.value), lambda answer=rating: self.rate(answer))
            )
            rating_row.addWidget(control)
        rating_row.addStretch()
        session.addWidget(self.rate_box)
        session.addStretch()
        self.session.hide()
        self.content.addStretch()
        self.timer = QTimer(self)
        self.timer.setInterval(22)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self.tick)
        self.start_button.clicked.connect(self.prepare)
        self.play_button.clicked.connect(self.begin)
        self.pause_button.clicked.connect(self.toggle_pause)
        self.stop_button.clicked.connect(self.finish)
        shortcut(self.session, "Escape", self.cancel_or_pause)
        shortcut(self.session, "Space", self.start_or_pause)
        shortcut(
            self.session,
            "Return",
            lambda: self.rate(Rating.GOOD) if self.active_seconds else self.start_or_pause(),
        )

    def preferences(self, settings: Preferences) -> None:
        if self.shapes and settings.tuning != self.settings.tuning:
            self.finish()
        self.settings = settings
        settings.apply_to(self.board)
        self.options.sync()

    def apply_preset(self, name: str) -> None:
        if name in PRESETS:
            self.sequence.setText(PRESETS[name])
        self.sequence.setEnabled(name != REVIEW)

    def review_pair(self, available: tuple[Voicing, ...]) -> Pair | None:
        by_key = {shape.key: shape for shape in available}
        tuning = self.settings.tuning.key
        due = {row["key"] for row in self.store.due(tuning) if row["skill"] == "Transition"}
        tried = [row for row in self.store.proficiency(tuning) if row["skill"] == "Transition"]
        for item in sorted(
            tried, key=lambda row: (row["key"] not in due, row["accuracy"], row["rating"])
        ):
            left, right = item["key"].removeprefix("transition:").split(">")
            if left in by_key and right in by_key:
                return Pair(by_key[left], by_key[right])
        return None

    def prepare(self) -> None:
        tuning = self.settings.tuning
        available = grouped_chords(tuning)
        preset = self.preset.currentText()
        try:
            if preset == REVIEW:
                pair = self.review_pair(
                    tuple(shape for shapes in available.values() for shape in shapes)
                )
                if pair is None:
                    raise ValueError("Rate a transition in this tuning to build a review list.")
                self.shapes = [pair.before, pair.after]
            else:
                tokens = re.split(r"[\s,→]+", self.sequence.text().strip())
                if not 2 <= len(tokens) <= 16:
                    raise ValueError("Enter 2–16 chord symbols separated by spaces.")
                self.shapes = [available[chord][0] for chord in resolve(tokens, available)]
        except ValueError as error:
            self.status.setText(str(error))
            return
        preset_values = [
            preset,
            self.sequence.text(),
            self.tempo.value(),
            self.hold.value(),
            self.gap.value(),
            self.repeat.value(),
            self.metronome.isChecked(),
        ]
        self.store.settings({"transition_round": preset_values})
        steps = self.shapes * self.repeat.value()
        pairs = (Pair(a, b) for a, b in zip(steps, steps[1:]) if a.key != b.key)
        self.pairs = list(dict.fromkeys(pairs))
        if not self.pairs:
            self.shapes.clear()
            self.status.setText("Choose at least two different chord shapes to practice a transition.")
            return
        if self.metronome.isChecked() and self.click is None:
            self.click = Metronome(self)
            for sound in self.click.sounds:
                sound.statusChanged.connect(self.update_audio_status)
        self.rated = []
        self.started = None
        self.active_seconds = 0
        self.last_beat = -1
        self.paused = None
        self.setup.hide()
        self.session.show()
        self.status.clear()
        self.play_button.show()
        self.pause_button.hide()
        self.stop_button.setText("Cancel")
        self.options.show()
        self.board_view.show()
        self.beats.hide()
        self.rating_visibility(False)
        opening = self.shapes[0]
        self.counter.setText(f"{self.tempo.value()} BPM")
        self.title.setText("Ready to play")
        self.detail.setText(f"First chord · {opening.chord.symbol}")
        self.board.chord(opening, tuning)
        focus_shape(self.options, opening)
        self.update_audio_status()
        self.play_button.setFocus()

    def update_audio_status(self) -> None:
        message = self.click.status_message() if self.metronome.isChecked() and self.click else ""
        self.audio_status.setText(message)
        self.audio_status.setVisible(bool(message))

    def begin(self) -> None:
        if not self.shapes or self.started is not None:
            return
        self.play_button.hide()
        self.pause_button.setText("Pause")
        self.pause_button.show()
        self.stop_button.setText("End set")
        self.beats.show()
        self.session.setFocus()
        self.started = monotonic()
        self.timer.start()
        self.tick()

    def start_or_pause(self) -> None:
        if self.started is None:
            self.begin()
        else:
            self.toggle_pause()

    def cancel_or_pause(self) -> None:
        if self.started is None:
            self.finish()
        else:
            self.toggle_pause()

    def rating_visibility(self, visible: bool) -> None:
        self.rate_box.setVisible(visible)
        for binding in self.rating_keys:
            binding.setEnabled(visible)

    def tick(self, *, redraw: bool = False) -> None:
        if self.started is None or self.paused is not None or self.active_seconds:
            return
        seconds = monotonic() - self.started
        beat = int(seconds * self.tempo.value() / 60)
        new_beat = beat != self.last_beat
        if not new_beat and not redraw:
            return
        per_chord = self.hold.value() + self.gap.value()
        total_chords = len(self.shapes) * self.repeat.value()
        # The final chord has a playing window but does not need a change window.
        duration_beats = total_chords * per_chord - self.gap.value()
        if beat >= duration_beats:
            self.active_seconds = duration_beats * 60 / self.tempo.value()
            self.timer.stop()
            self.prompt_rating()
            return
        self.last_beat = beat
        step, phase = divmod(beat, per_chord)
        shape = self.shapes[step % len(self.shapes)]
        next_shape = self.shapes[(step + 1) % len(self.shapes)]
        in_gap = phase >= self.hold.value()
        to_show = next_shape if in_gap else shape
        self.counter.setText(
            f"Repeat {step // len(self.shapes) + 1} of {self.repeat.value()} · {self.tempo.value()} BPM"
        )
        self.title.setText(f"Change to {next_shape.chord.symbol}" if in_gap else shape.chord.symbol)
        self.detail.setText(
            "Last chord"
            if step + 1 == total_chords
            else f"{to_show.name}  ·  {'From ' + shape.chord.symbol if in_gap else 'Next ' + next_shape.chord.symbol}"
        )
        self.beats.setText(
            f"Change {phase - self.hold.value() + 1}/{self.gap.value()}"
            if in_gap
            else f"Beat {phase + 1}/{self.hold.value()}"
        )
        self.board.chord(to_show, self.settings.tuning)
        if phase in (0, self.hold.value()) or self.last_beat == 0:
            focus_shape(self.options, to_show)
        if new_beat and self.metronome.isChecked() and self.click is not None:
            self.click.play(phase == 0)

    def toggle_pause(self) -> None:
        if self.started is None or self.active_seconds:
            return
        if self.paused is None:
            self.paused = monotonic()
            self.timer.stop()
            if self.click is not None:
                self.click.stop()
            self.pause_button.setText("Resume")
            self.title.setText("Progression paused")
            self.board_view.hide()
            self.beats.hide()
            self.detail.clear()
        else:
            self.started += monotonic() - self.paused
            self.paused = None
            self.pause_button.setText("Pause")
            self.board_view.show()
            self.beats.show()
            self.timer.start()
            self.tick(redraw=True)

    def prompt_rating(self) -> None:
        pair = self.pairs[len(self.rated)]
        self.title.setText(pair.label)
        self.counter.setText(f"Transition {len(self.rated) + 1} of {len(self.pairs)}")
        self.detail.setText(f"Rate the change from {pair.before.name} to {pair.after.name}.")
        self.pause_button.hide()
        self.audio_status.hide()
        self.board_view.hide()
        self.options.hide()
        self.beats.hide()
        self.rating_visibility(True)
        self.session.setFocus()

    def rate(self, rating: Rating) -> None:
        if not self.shapes or not self.active_seconds or len(self.rated) >= len(self.pairs):
            return
        pair = self.pairs[len(self.rated)]
        self.rated.append(
            Attempt(pair.key, pair.label, "Transition", rating, rating >= Rating.GOOD, 0.0)
        )
        if len(self.rated) == len(self.pairs):
            self.finish()
        else:
            self.prompt_rating()

    def finish(self) -> None:
        self.timer.stop()
        if self.click is not None:
            self.click.stop()
        if self.started is not None:
            elapsed = self.active_seconds or max(
                0, (self.paused if self.paused is not None else monotonic()) - self.started
            )
            self.store.record(self.settings.tuning.key, tuple(self.rated), elapsed)
            self.status.setText(f"Set ended · {len(self.rated)} of {len(self.pairs)} transitions rated.")
        self.shapes.clear()
        self.started = None
        self.paused = None
        self.active_seconds = 0
        self.session.hide()
        self.setup.show()

    def hideEvent(self, event: object) -> None:
        if self.started is not None and self.paused is None and not self.active_seconds:
            self.toggle_pause()
        super().hideEvent(event)
