"""Recall and guided practice sessions."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from random import Random
from time import monotonic, time
from typing import Generic, TypeVar

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QFormLayout, QGridLayout, QLineEdit, QProgressBar, QVBoxLayout, QWidget

from .chord_sets import CHORD_SETS
from .chords import BEGINNER, CATEGORIES, Chord, Voicing, grouped_chords
from .exercises import Card, Config, Kind, STAGES, generate, hand_finger
from .fretboard import CHORD_LEGEND, CYAN, GUESS_MARKER, NOTE_LEGEND, FretboardView, Legend, Marker
from .learning import Rating, select
from .scaling import UIScale
from .music import FRETS, SHARPS, STRINGS, Position, parse_note
from .store import Attempt, Store
from .widgets import (
    BoardOptions,
    ChordDetails,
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

T = TypeVar("T")
ORDERS = ("Adaptive", "Random", "Sequential")
RATINGS = ("Again", "Hard", "Good", "Easy")
RATING_HINTS = (
    "I could not remember or play it.",
    "I remembered it with considerable effort.",
    "I played it correctly.",
    "I played it correctly and immediately.",
)


def shortcut(widget: QWidget, key: str, action) -> QShortcut:
    binding = QShortcut(QKeySequence(key), widget)
    binding.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
    binding.setAutoRepeat(False)
    binding.activated.connect(action)
    return binding


class Flashcards(Page, Generic[T]):
    def __init__(self, store: Store, legend: Legend) -> None:
        super().__init__()
        self.store = store
        self.settings = Preferences()
        self.cards: list[T] = []
        self.i = 0
        self.limit = 0
        self.revealed = False
        self.paused_at: float | None = None
        self.started_at = self.response = 0.0
        self.session = QWidget()
        self.session.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.session_layout = QVBoxLayout(self.session)
        self.session_layout.setContentsMargins(0, 0, 0, 0)
        self.content.addWidget(self.session)
        self.session.hide()
        self.counter = label(style="muted")
        self.clock = label(style="status")
        self.pause_button = button("Pause")
        self.end_button = button("End round")
        heading = row(self.counter, self.clock)
        heading.addStretch()
        heading.addWidget(self.pause_button)
        heading.addWidget(self.end_button)
        self.session_layout.addLayout(heading)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(5)
        self.session_layout.addWidget(self.progress)
        self.question = label(style="question", wrap=True)
        self.session_layout.addWidget(self.question)
        self.interaction = QWidget()
        self.interaction_layout = QVBoxLayout(self.interaction)
        self.interaction_layout.setContentsMargins(0, 0, 0, 0)
        self.session_layout.addWidget(self.interaction)
        self.board_view = FretboardView(legend)
        self.board = self.board_view.board
        self.options = BoardOptions(self.board, note_layers=False)
        self.interaction_layout.addWidget(self.options)
        self.interaction_layout.addWidget(self.board_view)
        self.feedback = label(style="status", wrap=True)
        self.interaction_layout.addWidget(self.feedback)
        self.reveal_button = button("Reveal answer  ·  Space", True)
        reveal_row = row(self.reveal_button)
        reveal_row.addStretch()
        self.interaction_layout.addLayout(reveal_row)
        self.rating_box = QWidget()
        rating_row = row()
        rating_row.setContentsMargins(0, 0, 0, 0)
        self.rating_box.setLayout(rating_row)
        for rating, name, hint in zip(Rating, RATINGS, RATING_HINTS, strict=True):
            key = str(rating.value)
            control = button(f"{key}  {name}", rating == Rating.GOOD)
            control.setToolTip(f"{hint} Press {key} to rate.")
            control.clicked.connect(lambda checked=False, answer=rating: self.rate(answer))
            rating_row.addWidget(control)
            binding = shortcut(self.rating_box, key, lambda answer=rating: self.rate(answer))
            binding.setContext(Qt.ShortcutContext.WindowShortcut)
            binding.setKeys([QKeySequence(key), QKeySequence(f"Num+{key}")])
        rating_row.addStretch()
        self.interaction_layout.addWidget(self.rating_box)
        self.space_key = shortcut(self.session, "Space", self.space)
        self.enter_key = shortcut(self.session, "Return", self.enter)
        self.keypad_enter = shortcut(self.session, "Enter", self.enter)
        shortcut(self.session, "Escape", self.pause)
        self.reveal_button.clicked.connect(self.reveal)
        self.pause_button.clicked.connect(self.pause)
        self.end_button.clicked.connect(self.finish)
        self.timer = QTimer(self)
        self.timer.setInterval(100)
        self.timer.timeout.connect(self.tick)
        self.status = label(style="status", wrap=True)
        self.content.addWidget(self.status)
        self.setup = QWidget()
        self.content.insertWidget(0, self.setup)
        self.content.addStretch()

    @property
    def current(self) -> T:
        return self.cards[self.i]

    def preferences(self, settings: Preferences) -> None:
        if self.cards and settings.tuning != self.settings.tuning:
            self.finish()
        self.settings = settings
        settings.apply_to(self.board)
        self.options.sync()

    def set_ui_scale(self, scale: UIScale) -> None:
        super().set_ui_scale(scale)
        self.progress.setFixedHeight(scale.pixels(5))

    def begin(self, cards: list[T], limit: int) -> None:
        if not cards:
            self.status.setText("No exercises match these choices. Adjust the filters and try again.")
            return
        self.limit = limit
        self.cards, self.i = cards, 0
        self.progress.setRange(0, len(cards))
        self.setup.hide()
        self.status.clear()
        self.session.show()
        self.next_card()

    def next_card(self) -> None:
        self.revealed = False
        self.paused_at = None
        self.started_at = monotonic()
        self.response = 0
        self.interaction.show()
        self.rating_box.hide()
        self.space_key.setEnabled(True)
        self.clock.clear()
        self.pause_button.setText("Pause")
        self.reveal_button.show()
        self.feedback.clear()
        self.progress.setValue(self.i)
        self.counter.setText(f"Card {self.i + 1} of {len(self.cards)}")
        self.show_front()
        self.session.setFocus()
        self.timer.start()
        self.tick()

    def tick(self) -> None:
        if self.limit and not self.revealed and self.paused_at is None:
            remaining = self.limit - self.elapsed()
            self.clock.setText(f"{max(0, int(remaining + .999))} s")
            if remaining <= 0:
                self.reveal(timed_out=True)

    def elapsed(self) -> float:
        return (self.paused_at if self.paused_at is not None else monotonic()) - self.started_at

    def reveal(self, *, timed_out: bool = False) -> None:
        if not self.cards or self.revealed or self.paused_at is not None:
            return
        self.revealed = True
        self.response = self.elapsed()
        self.timer.stop()
        self.space_key.setEnabled(False)
        self.clock.setText("Time up" if timed_out else f"{self.response:.1f} s")
        self.reveal_button.hide()
        self.show_answer()
        self.rating_box.show()
        self.session.setFocus()

    def space(self) -> None:
        self.reveal()

    def enter(self) -> None:
        if self.paused_at is not None:
            self.pause()
        elif self.revealed:
            self.rate(Rating.GOOD)
        else:
            self.reveal()

    def rate(self, rating: Rating) -> None:
        if not self.cards or not self.revealed or self.paused_at is not None:
            return
        self.store.record(self.settings.tuning.key, self.observations(rating), self.elapsed())
        self.i += 1
        if self.i >= len(self.cards):
            self.finish()
        else:
            self.next_card()

    def pause(self) -> None:
        if not self.cards:
            return
        if self.paused_at is None:
            self.paused_at = monotonic()
            self.timer.stop()
            self.interaction.hide()
            self.question.setText("Practice paused")
            self.pause_button.setText("Resume")
            self.clock.clear()
            self.session.setFocus()
        else:
            self.started_at += monotonic() - self.paused_at
            self.paused_at = None
            self.last_question()
            self.interaction.show()
            self.pause_button.setText("Pause")
            self.session.setFocus()
            self.timer.start()
            self.tick()

    def hideEvent(self, event: object) -> None:
        if self.cards and self.paused_at is None:
            self.pause()
        super().hideEvent(event)

    def finish(self) -> None:
        self.timer.stop()
        if self.i < len(self.cards):
            self.store.record(self.settings.tuning.key, (), self.elapsed())
        self.status.setText(self.round_summary())
        self.cards.clear()
        self.paused_at = None
        self.session.hide()
        self.setup.show()

    def round_summary(self) -> str:
        return f"Round ended · {self.i} of {len(self.cards)} cards rated."

    def show_front(self) -> None:
        raise NotImplementedError

    def show_answer(self) -> None:
        raise NotImplementedError

    def last_question(self) -> None:
        raise NotImplementedError

    def observations(self, rating: Rating) -> tuple[Attempt, ...]:
        raise NotImplementedError


class NotePractice(Flashcards[Card]):
    def __init__(self, store: Store) -> None:
        super().__init__(store, NOTE_LEGEND)
        self.config = Config()
        self.checked: bool | None = None
        self.selected: set[Position] = set()
        setup = QVBoxLayout(self.setup)
        setup.setContentsMargins(0, 0, 0, 0)
        frame, controls = panel()
        setup.addWidget(frame)
        self.stage = combo((*STAGES, "Custom"), "Frets 0–5 · natural notes")
        self.stage.setAccessibleName("Learning stage")
        controls.addLayout(row(label("Learning stage"), self.stage))
        self.strings = {
            s: check(f"{s} {self.settings.tuning.string_name(s, False)}", True) for s in STRINGS
        }
        controls.addLayout(row(label("Strings"), *self.strings.values()))
        self.minimum, self.maximum = spin(0, FRETS, 0), spin(0, FRETS, 5)
        self.minimum.setAccessibleName("Minimum fret")
        self.maximum.setAccessibleName("Maximum fret")
        self.notes = combo(("Natural", "Accidentals", "Chromatic"))
        first = row(label("Frets"), self.minimum, label("to"), self.maximum, self.notes)
        first.addStretch()
        controls.addLayout(first)
        self.specific = QLineEdit()
        self.specific.setPlaceholderText("All matching notes")
        controls.addLayout(row(label("Specific notes"), self.specific))
        self.open = check("Include open strings", True)
        self.octave = check("Require octave")
        self.alternatives = check("Accept alternate locations", True)
        controls.addLayout(row(self.open, self.octave, self.alternatives))
        self.hand = spin(0, FRETS, 0)
        self.hand.setSpecialValueText("Off")
        self.hand.setToolTip(
            "Show a finger number for frets within four fingers of the index-finger fret."
        )
        self.hand.setAccessibleName("Index finger fret")
        controls.addLayout(row(label("Hand position · index fret"), self.hand))
        kinds = QGridLayout()
        self.kinds = {kind: check(kind.value) for kind in Kind}
        for index, control in enumerate(self.kinds.values()):
            kinds.addWidget(control, index // 2, index % 2)
        controls.addWidget(label("Exercise types", "section"))
        controls.addLayout(kinds)
        self.size = spin(1, 150, 12, " cards")
        self.size.setAccessibleName("Round size")
        self.duration = spin(0, 300, 0, " s")
        self.duration.setSpecialValueText("Untimed")
        self.duration.setAccessibleName("Time limit per card")
        self.order = combo(ORDERS)
        self.order.setAccessibleName("Exercise order")
        controls.addLayout(row(self.size, self.duration, self.order))
        start = button("Start note round", True)
        start.clicked.connect(self.start_round)
        start_row = row(start)
        start_row.addStretch()
        setup.addLayout(start_row)
        self.stage.currentTextChanged.connect(self.load_stage)
        for widget in (
            *self.strings.values(),
            self.open,
            self.octave,
            self.alternatives,
            *self.kinds.values(),
        ):
            widget.toggled.connect(self.mark_custom)
        for widget in (self.minimum, self.maximum, self.hand):
            widget.valueChanged.connect(self.mark_custom)
        self.notes.currentIndexChanged.connect(self.mark_custom)
        self.specific.textEdited.connect(self.mark_custom)
        self.stage_loading = False
        self.load_stage(self.stage.currentText())
        self.restore()

        self.entry = QWidget()
        self.text = QLineEdit()
        self.text.setPlaceholderText("Type a note such as F# or B♭3")
        self.text.setAccessibleName("Note answer")
        self.pitch_choices = combo(("Choose a note", *SHARPS))
        self.pitch_choices.setAccessibleName("Choose a note name")
        self.octave_choice = spin(-2, 12, 3)
        self.octave_choice.setAccessibleName("Answer octave")
        self.submit = button("Check answer")
        self.entry.setLayout(row(self.text, self.pitch_choices, self.octave_choice, self.submit))
        self.interaction_layout.insertWidget(2, self.entry)
        self.submit.clicked.connect(self.check_answer)
        self.text.returnPressed.connect(self.check_answer)
        self.board.clicked.connect(self.choose_position)

    def preferences(self, settings: Preferences) -> None:
        super().preferences(settings)
        for string, control in self.strings.items():
            control.setText(f"{string} {settings.tuning.string_name(string, False)}")

    def mark_custom(self) -> None:
        if not self.stage_loading:
            self.stage.setCurrentText("Custom")

    def load_stage(self, name: str) -> None:
        if name not in STAGES:
            return
        config = STAGES[name]
        self.stage_loading = True
        for string, control in self.strings.items():
            control.setChecked(string in config.strings)
        for kind, control in self.kinds.items():
            control.setChecked(kind in config.kinds)
        self.minimum.setValue(config.minimum)
        self.maximum.setValue(config.maximum)
        self.notes.setCurrentText(config.notes)
        self.specific.clear()
        self.open.setChecked(config.include_open)
        self.octave.setChecked(config.require_octave)
        self.alternatives.setChecked(config.alternatives)
        self.hand.setValue(config.hand or 0)
        self.stage_loading = False

    def restore(self) -> None:
        saved = self.store.get("note_round")
        if not isinstance(saved, dict):
            return
        self.stage_loading = True
        self.stage.setCurrentText(saved.get("stage", self.stage.currentText()))
        for string, control in self.strings.items():
            control.setChecked(string in saved["strings"])
        for kind, control in self.kinds.items():
            control.setChecked(kind.value in saved["kinds"])
        self.minimum.setValue(saved["minimum"])
        self.maximum.setValue(saved["maximum"])
        self.notes.setCurrentText(saved["notes"])
        self.specific.setText(saved["text"])
        self.open.setChecked(saved["include_open"])
        self.octave.setChecked(saved["require_octave"])
        self.alternatives.setChecked(saved["alternatives"])
        self.hand.setValue(saved["hand"] or 0)
        self.size.setValue(saved["size"])
        self.duration.setValue(saved["limit"])
        self.order.setCurrentText(saved["order"])
        self.stage_loading = False

    def start_round(self) -> None:
        if self.minimum.value() > self.maximum.value():
            self.status.setText("The last fret must be at or above the first fret.")
            return
        text = self.specific.text()
        try:
            specific = frozenset(parse_note(s).pitch_class for s in text.replace(",", " ").split())
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.config = Config(
            tuple(s for s, w in self.strings.items() if w.isChecked()),
            self.minimum.value(),
            self.maximum.value(),
            self.notes.currentText(),
            specific,
            self.open.isChecked(),
            self.octave.isChecked(),
            self.alternatives.isChecked(),
            self.hand.value() or None,
            self.size.value(),
            self.duration.value(),
            self.order.currentText(),
            tuple(k for k, w in self.kinds.items() if w.isChecked()),
        )
        saved = asdict(self.config)
        del saved["specific"]
        saved.update(text=text, stage=self.stage.currentText())
        self.store.settings({"note_round": saved})
        tuning = self.settings.tuning
        candidates = generate(tuning, self.config)
        reviews = self.store.reviews(tuning.key)
        for card in candidates:
            recall = reviews.get(card.key)
            execution = reviews.get(f"execute:{card.key}")
            if execution is not None and (recall is None or execution.due < recall.due):
                reviews[card.key] = execution
        cards = select(
            [(card.key, card) for card in candidates],
            self.config.size,
            self.config.order,
            reviews,
            time(),
            Random(),
        )
        if not self.options.has_user_region:
            self.options.set_region(self.config.minimum, self.config.maximum)
        self.begin(cards, self.config.limit)

    def last_question(self) -> None:
        self.question.setText(self.current.prompt)

    def show_front(self) -> None:
        self.checked = None
        self.selected.clear()
        self.last_question()
        card = self.current
        identify = card.kind == Kind.IDENTIFY
        self.entry.setVisible(identify)
        self.octave_choice.setVisible(card.octave)
        self.text.clear()
        self.pitch_choices.setCurrentIndex(0)
        self.focus_card()
        self.board.display({card.source: Marker(color=CYAN)} if card.source else {})
        if not identify:
            self.feedback.setText(
                "Try it on your guitar. You can also mark positions here and press Enter to check."
            )

    def focus_card(self, reveal: bool = False) -> None:
        card = self.current
        frets = [pos.fret for pos in card.answer]
        if not reveal and card.kind != Kind.EVERY:
            first, last = self.options.partial_range
            frets = [min(frets, key=lambda fret: max(first - fret, fret - last, 0))]
        if card.source is not None:
            frets.append(card.source.fret)
        self.options.fit_frets(frets)

    def enter(self) -> None:
        if not self.revealed and self.paused_at is None:
            self.check_answer()
        else:
            super().enter()

    def choose_position(self, pos: Position) -> None:
        if (
            not self.cards
            or self.revealed
            or self.paused_at is not None
            or self.current.kind == Kind.IDENTIFY
        ):
            return
        if pos in self.selected:
            self.selected.remove(pos)
        else:
            if self.current.kind != Kind.EVERY:
                self.selected.clear()
            self.selected.add(pos)
        markers = {pos: GUESS_MARKER for pos in self.selected}
        if self.current.source is not None:
            markers.setdefault(self.current.source, Marker(color=CYAN))
        self.board.display(markers)
        self.feedback.setText(f"{len(self.selected)} selected · Enter to check")

    def check_answer(self) -> None:
        if not self.cards or self.revealed or self.paused_at is not None:
            return
        card = self.current
        if card.kind == Kind.IDENTIFY:
            entry = self.text.text().strip()
            if not entry and self.pitch_choices.currentIndex():
                entry = self.pitch_choices.currentText()
                if card.octave:
                    entry += str(self.octave_choice.value())
            if entry:
                try:
                    parsed = parse_note(entry)
                    self.checked = (
                        parsed.midi == card.pitch
                        if card.octave
                        else parsed.pitch_class == card.pitch % 12
                    )
                except ValueError as error:
                    self.feedback.setText(str(error))
                    return
        elif self.selected:
            allowed = set(card.answer)
            self.checked = (
                self.selected == allowed if card.kind == Kind.EVERY else self.selected <= allowed
            )
        self.reveal()

    def show_answer(self) -> None:
        card = self.current
        tuning = self.settings.tuning
        self.entry.hide()
        self.focus_card(reveal=True)
        markers = {}
        descriptions = []
        for pos in card.answer:
            name = tuning.name_of(tuning.pitch(pos))
            finger = hand_finger(pos, self.config.hand)
            markers[pos] = Marker(
                finger or tuning.name_of(tuning.pitch(pos), False), finger=bool(finger and pos.fret)
            )
            descriptions.append(
                f"{name} · string {pos.string} ({tuning.string_name(pos.string, False)}) · fret {pos.fret}"
                + (f" · finger {finger}" if finger and finger != "O" else "")
            )
        if card.source is not None:
            markers.setdefault(card.source, Marker(color=CYAN))
        for pos in self.selected - set(card.answer):
            markers.setdefault(pos, Marker("×", "#ec8790"))
        self.board.display(markers)
        prefix = "" if self.checked is None else "Correct. " if self.checked else "Answer differed. "
        suffix = "\nRate your recall. For playing prompts, rate what you played."
        self.feedback.setText(prefix + "   |   ".join(descriptions) + suffix)

    def observations(self, rating: Rating) -> tuple[Attempt, ...]:
        card = self.current
        played = tuple(pos for pos in card.answer if pos in self.selected) or card.answer[:1]
        if card.kind == Kind.EVERY:
            played = card.answer
        correct = rating >= Rating.GOOD if self.checked is None else self.checked
        recall = rating
        if self.checked is False:
            recall = Rating.AGAIN
        elif self.checked is True:
            recall = max(rating, Rating.HARD)
        result = [Attempt(card.key, card.prompt, card.skill, recall, correct, self.response, played)]
        if card.kind != Kind.IDENTIFY:
            result.append(
                Attempt(
                    f"execute:{card.key}",
                    card.prompt,
                    "Execution",
                    rating,
                    rating >= Rating.GOOD,
                    self.response,
                    played,
                    False,
                )
            )
        return tuple(result)


@dataclass(frozen=True)
class ChordCard:
    chord: Chord
    shapes: tuple[Voicing, ...]
    specific: bool = False

    @property
    def key(self) -> str:
        return f"shape:{self.shapes[0].key}" if self.specific else f"chord:{self.chord.symbol}"


class ChordPractice(Flashcards[ChordCard]):
    def __init__(self, store: Store) -> None:
        super().__init__(store, CHORD_LEGEND)
        self.guided = False
        self.furthest_index = 0
        setup = QVBoxLayout(self.setup)
        setup.setContentsMargins(0, 0, 0, 0)
        frame, controls = panel()
        setup.addWidget(frame)
        self.form = QFormLayout()
        self.form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.mode = combo(("Recall", "Guided"))
        self.mode.setAccessibleName("Chord practice mode")
        self.category = combo(("Beginner mix", "All categories", *CATEGORIES))
        self.size = spin(1, 150, 12)
        self.limit_control = spin(0, 300, 0, " s")
        self.limit_control.setSpecialValueText("Untimed")
        self.order = combo(ORDERS)
        self.by_shape = check("Prompt for a specific voicing")
        self.guided_selection = combo(CHORD_SETS)
        self.guided_selection.setAccessibleName("Guided chord selection")
        self.guided_size = spin(1, 150, 12)
        self.guided_shuffle = check("Shuffle chord order")
        self.guided_description = label(style="muted", wrap=True)
        self.form.addRow("Mode", self.mode)
        self.form.addRow("Chord category", self.category)
        self.form.addRow("Cards per round", self.size)
        self.form.addRow("Time per card", self.limit_control)
        self.form.addRow("Selection", self.order)
        self.form.addRow(self.by_shape)
        self.form.addRow("Chord selection", self.guided_selection)
        self.form.addRow(self.guided_description)
        self.form.addRow("Maximum chords", self.guided_size)
        self.form.addRow(self.guided_shuffle)
        controls.addLayout(self.form)
        self.start_button = button("Start chord round", True)
        self.start_button.clicked.connect(self.start_round)
        start_row = row(self.start_button)
        start_row.addStretch()
        setup.addLayout(start_row)
        saved = store.get("chord_round")
        if isinstance(saved, list) and len(saved) == 5:
            category, size, limit, order, by_shape = saved
            self.category.setCurrentText(category)
            self.size.setValue(size)
            self.limit_control.setValue(limit)
            self.order.setCurrentText(order)
            self.by_shape.setChecked(by_shape)
        saved = store.get("guided_chord_round")
        if isinstance(saved, list) and len(saved) == 3:
            selection, size, shuffle = saved
            self.guided_selection.setCurrentText(selection)
            self.guided_size.setValue(size)
            self.guided_shuffle.setChecked(shuffle)
        self.mode.setCurrentText(str(store.get("chord_practice_mode", "Recall")))
        self.mode.currentTextChanged.connect(self.update_mode)
        self.guided_selection.currentTextChanged.connect(self.update_mode)
        self.update_mode()

        self.voicing_pick = combo(())
        self.voicing_pick.setAccessibleName("Chord voicing")
        self.details = ChordDetails(show_about=True)
        self.interaction_layout.insertWidget(0, self.voicing_pick)
        self.interaction_layout.insertWidget(3, self.details)
        self.voicing_pick.currentIndexChanged.connect(self.show_voicing)
        self.shown: Voicing | None = None
        self.chord_navigation = QWidget()
        self.previous_button = button("Previous chord")
        self.previous_button.setToolTip("Backspace")
        self.next_button = button("Next chord", True)
        self.next_button.setToolTip("Enter or Space")
        actions = row(self.previous_button, self.next_button)
        actions.setContentsMargins(0, 0, 0, 0)
        actions.addStretch()
        self.chord_navigation.setLayout(actions)
        self.interaction_layout.insertWidget(0, self.chord_navigation)
        self.previous_button.clicked.connect(lambda: self.move_chord(-1))
        self.next_button.clicked.connect(lambda: self.move_chord(1))
        previous_key = shortcut(self.session, "Backspace", lambda: self.move_chord(-1))
        previous_key.setContext(Qt.ShortcutContext.WindowShortcut)

    @property
    def revisiting(self) -> bool:
        return not self.guided and self.i < self.furthest_index

    def preferences(self, settings: Preferences) -> None:
        super().preferences(settings)
        self.update_mode()

    def update_mode(self) -> None:
        guided = self.mode.currentText() == "Guided"
        for field in (self.category, self.size, self.limit_control, self.order, self.by_shape):
            self.form.setRowVisible(field, not guided)
        for field in (
            self.guided_selection,
            self.guided_size,
            self.guided_description,
            self.guided_shuffle,
        ):
            self.form.setRowVisible(field, guided)
        self.start_button.setText("Start guided round" if guided else "Start chord round")
        if guided:
            selection = CHORD_SETS[self.guided_selection.currentText()]
            tuning = self.settings.tuning
            count = len(selection.chords(tuning))
            summary = (
                f"{count} {'chord' if count == 1 else 'chords'} available in {tuning.name}."
                if count
                else f"No voicings available for this selection in {tuning.name}."
            )
            self.guided_description.setText(f"{selection.description} {summary}")
            self.start_button.setEnabled(count > 0)
        else:
            self.start_button.setEnabled(True)

    def start_round(self) -> None:
        self.guided = self.mode.currentText() == "Guided"
        self.furthest_index = 0
        self.options.marker_notes.setChecked(self.guided)
        self.store.settings({"chord_practice_mode": self.mode.currentText()})
        if self.guided:
            self.start_guided_round()
            return
        category = self.category.currentText()
        categories = (
            BEGINNER
            if category == "Beginner mix"
            else CATEGORIES
            if category == "All categories"
            else (category,)
        )
        tuning = self.settings.tuning
        restricted = grouped_chords(tuning, categories)
        library = grouped_chords(tuning)
        candidates: list[ChordCard] = []
        for chord, shapes in restricted.items():
            if self.by_shape.isChecked():
                candidates.extend(ChordCard(chord, (shape,), True) for shape in shapes)
            else:
                extra = tuple(shape for shape in library[chord] if shape not in shapes)
                candidates.append(ChordCard(chord, shapes + extra))
        self.store.settings(
            {
                "chord_round": [
                    category,
                    self.size.value(),
                    self.limit_control.value(),
                    self.order.currentText(),
                    self.by_shape.isChecked(),
                ]
            }
        )
        cards = select(
            [(card.key, card) for card in candidates],
            self.size.value(),
            self.order.currentText(),
            self.store.reviews(tuning.key),
            time(),
            Random(),
        )
        self.begin(cards, self.limit_control.value())

    def start_guided_round(self) -> None:
        name = self.guided_selection.currentText()
        count, shuffle = self.guided_size.value(), self.guided_shuffle.isChecked()
        self.store.settings({"guided_chord_round": [name, count, shuffle]})
        cards = [
            ChordCard(chord, shapes)
            for chord, shapes in CHORD_SETS[name].chords(self.settings.tuning).items()
        ]
        if shuffle:
            Random().shuffle(cards)
        self.begin(cards[:count], limit=0)

    def move_chord(self, step: int) -> None:
        if not self.cards or self.paused_at is not None:
            return
        if step > 0 and not (self.guided or self.revisiting):
            return
        index = self.i + step
        if index == len(self.cards):
            self.finish()
        elif 0 <= index < len(self.cards):
            self.store.record(self.settings.tuning.key, (), self.elapsed())
            self.i = index
            self.next_card()

    def enter(self) -> None:
        if (self.guided or self.revisiting) and self.paused_at is None:
            self.move_chord(1)
        else:
            super().enter()

    def space(self) -> None:
        if self.guided or self.revisiting:
            self.enter()
        else:
            super().space()

    def round_summary(self) -> str:
        if self.guided:
            return "Guided round ended."
        rated = max(self.i, self.furthest_index)
        return f"Round ended · {rated} of {len(self.cards)} cards rated."

    def rate(self, rating: Rating) -> None:
        if not self.revisiting:
            super().rate(rating)

    def last_question(self) -> None:
        card = self.current
        title = card.chord.title
        if card.chord.quality == "power":
            title = f"{title} (power chord)"
        if self.guided or self.revisiting:
            self.question.setText(title)
            return
        shape = card.shapes[0]
        specific = f" · {shape.name} (fret {min(p.fret for p in shape.played)})" if card.specific else ""
        self.question.setText(f"Play {title}{specific}.")

    def show_front(self) -> None:
        self.furthest_index = max(self.furthest_index, self.i)
        self.last_question()
        self.shown = None
        self.chord_navigation.setVisible(self.guided or self.i > 0)
        self.previous_button.setEnabled(self.i > 0)
        self.next_button.setVisible(self.guided or self.revisiting)
        if self.guided or self.revisiting:
            suffix = self.guided_selection.currentText() if self.guided else "Already rated"
            self.counter.setText(f"Chord {self.i + 1} of {len(self.cards)} · {suffix}")
            self.reveal_button.hide()
            self.revealed = self.revisiting
            self.next_button.setText("Finish round" if self.i == len(self.cards) - 1 else "Next chord")
            self.show_voicings()
            return
        for widget in (self.voicing_pick, self.board_view, self.options, self.details):
            widget.hide()

    def show_answer(self) -> None:
        self.show_voicings()
        self.feedback.setText("Rate how you played the chord you selected.")

    def show_voicings(self) -> None:
        card = self.current
        self.voicing_pick.blockSignals(True)
        self.voicing_pick.clear()
        for i, shape in enumerate(card.shapes):
            frets = " ".join("X" if stop.fret is None else str(stop.fret) for stop in shape.stops)
            self.voicing_pick.addItem(f"{'Recommended · ' if i == 0 else ''}{shape.name}  [{frets}]")
        self.voicing_pick.blockSignals(False)
        for widget in (self.voicing_pick, self.board_view, self.options, self.details):
            widget.show()
        self.voicing_pick.setVisible(len(card.shapes) > 1)
        self.show_voicing(0)

    def show_voicing(self, index: int) -> None:
        if not self.cards or index < 0:
            return
        shape = self.current.shapes[index]
        self.shown = shape
        self.board.chord(shape, self.settings.tuning)
        focus_shape(self.options, shape)
        self.details.show_shape(shape, self.settings.tuning)

    def observations(self, rating: Rating) -> tuple[Attempt, ...]:
        card = self.current
        shape = self.shown or card.shapes[0]
        correct = rating >= Rating.GOOD
        chord = Attempt(
            f"chord:{card.chord.symbol}",
            card.chord.title,
            "Chord",
            rating,
            correct,
            self.response,
            counts=not card.specific,
        )
        voicing = Attempt(
            f"shape:{shape.key}",
            f"{card.chord.symbol} · {shape.name}",
            "Voicing",
            rating,
            correct,
            self.response,
            shape.played,
            card.specific,
        )
        return chord, voicing
