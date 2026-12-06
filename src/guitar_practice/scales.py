"""Scale recall rounds and interactive scale diagrams."""

from __future__ import annotations

from itertools import groupby
from random import Random
from time import time

from PySide6.QtWidgets import QComboBox, QFormLayout, QGridLayout, QVBoxLayout

from .fretboard import CYAN, FretboardView, Legend, Marker
from .learning import Rating, select
from .music import FRETS, SCALES, STANDARD, STRINGS, Position, Tuning
from .practice import ORDERS, Flashcards
from .scale_patterns import ScalePattern, scale_pattern
from .store import Attempt, Store
from .widgets import BoardOptions, Page, Preferences, button, check, combo, label, panel, row, spin

SCALE_ROOT = Marker("1")
SCALE_LEGEND: Legend = ((SCALE_ROOT, "Root"), (Marker(color=CYAN), "Other scale degrees"))
DIAGRAM_HEIGHT = 305


def string_picker() -> QComboBox:
    picker = QComboBox()
    for string in STRINGS:
        picker.addItem("", string)
    return picker


def show_string_names(picker: QComboBox, tuning: Tuning) -> None:
    for index, string in enumerate(STRINGS):
        picker.setItemText(index, f"{string}  ·  {tuning.string_name(string)}")


def focus_pattern(options: BoardOptions, path: tuple[Position, ...]) -> None:
    frets = [pos.fret for pos in path]
    if options.has_user_region:
        options.fit_frets(frets)
        return
    last = min(FRETS, max(max(frets) + 1, min(frets) + 4, 5))
    first = max(0, min(min(frets) - 1, last - 5))
    options.set_region(first, last)


def scale_title(pattern: ScalePattern, tuning: Tuning) -> str:
    root = pattern.note_names(tuning)[0]
    return f"{root} {pattern.name.lower()}"


def display_pattern(options: BoardOptions, pattern: ScalePattern) -> str:
    focus_pattern(options, pattern.path)
    options.board.display(
        {
            pos: SCALE_ROOT if degree == "1" else Marker(degree, CYAN)
            for pos, degree in zip(pattern.path, pattern.degrees, strict=True)
        }
    )
    note_names = " → ".join(pattern.note_names(options.board.tuning))
    frets = [
        f"String {string}   " + " → ".join(str(pos.fret) for pos in group)
        for string, group in groupby(pattern.path, key=lambda pos: pos.string)
    ]
    return note_names + "\n" + "   ·   ".join(frets)


class ScalePractice(Flashcards[ScalePattern]):
    def __init__(self, store: Store) -> None:
        super().__init__(store, SCALE_LEGEND)
        self.board.horizontal_min_height = DIAGRAM_HEIGHT
        setup = QVBoxLayout(self.setup)
        setup.setContentsMargins(0, 0, 0, 0)
        frame, controls = panel()
        setup.addWidget(frame)
        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        controls.addLayout(form)

        self.scales = {name: check(name, name in ("Major", "Minor pentatonic")) for name in SCALES}
        grid = QGridLayout()
        for index, control in enumerate(self.scales.values()):
            grid.addWidget(control, *divmod(index, 2))
        form.addRow("Scales", grid)

        self.string = string_picker()
        self.first, self.last = spin(0, FRETS, 3), spin(0, FRETS, 7)
        self.first.setSpecialValueText("Open (0)")
        self.last.setSpecialValueText("Open (0)")
        self.first.setAccessibleName("First starting fret")
        self.last.setAccessibleName("Last starting fret")
        self.first.valueChanged.connect(lambda value: self.last.setValue(max(value, self.last.value())))
        self.last.valueChanged.connect(lambda value: self.first.setValue(min(value, self.first.value())))
        self.octaves = spin(1, 2, 1)
        self.size = spin(1, 150, 10)
        self.order = combo(ORDERS)
        form.addRow("Starting string", self.string)
        form.addRow("Starting frets", row(self.first, label("to"), self.last))
        form.addRow("Octaves", self.octaves)
        form.addRow("Cards per round", self.size)
        form.addRow("Selection", self.order)
        self.start_button = button("Start scale round", True)
        self.start_button.clicked.connect(self.start_round)
        actions = row(self.start_button)
        actions.addStretch()
        setup.addLayout(actions)

        self.pattern_details = label(wrap=True)
        self.interaction_layout.insertWidget(2, self.pattern_details)

    def preferences(self, settings: Preferences) -> None:
        super().preferences(settings)
        show_string_names(self.string, settings.tuning)

    def start_round(self) -> None:
        selected = [name for name, control in self.scales.items() if control.isChecked()]
        if not selected:
            self.status.setText("Select at least one scale to practice.")
            return
        tuning = self.settings.tuning
        candidates = []
        for fret in range(self.first.value(), self.last.value() + 1):
            start = Position(self.string.currentData(), fret)
            for name in selected:
                pattern = scale_pattern(tuning, name, start, self.octaves.value())
                if pattern is not None:
                    candidates.append((pattern.key, pattern))
        if not candidates:
            self.status.setText("No patterns fit. Try an earlier fret, a lower string or fewer octaves.")
            return
        cards = select(
            candidates,
            self.size.value(),
            self.order.currentText(),
            self.store.reviews(tuning.key),
            time(),
            Random(),
        )
        self.begin(cards, limit=0)
        if len(candidates) < len(selected) * (self.last.value() - self.first.value() + 1):
            self.status.setText("This round skips patterns that won't fit on the neck.")

    def show_front(self) -> None:
        self.last_question()
        start = self.current.start
        focus_pattern(self.options, (start,))
        self.board.display({start: SCALE_ROOT})
        self.pattern_details.hide()

    def last_question(self) -> None:
        pattern = self.current
        title = scale_title(pattern, self.settings.tuning)
        length = "1 octave" if pattern.octaves == 1 else "2 octaves"
        self.question.setText(f"Play {title} up and back · {length}")
        fret = "open" if pattern.start.fret == 0 else f"fret {pattern.start.fret}"
        self.feedback.setText(f"Start on string {pattern.start.string} · {fret}")

    def show_answer(self) -> None:
        self.pattern_details.setText(display_pattern(self.options, self.current))
        self.pattern_details.show()

    def observations(self, rating: Rating) -> tuple[Attempt, ...]:
        pattern = self.current
        title = scale_title(pattern, self.settings.tuning)
        start = pattern.start
        description = f"{title} · string {start.string}, fret {start.fret} · {pattern.octaves} oct."
        return (
            Attempt(pattern.key, description, "Scale", rating, rating >= Rating.GOOD, self.response),
        )


class ScaleExplorer(Page):
    def __init__(self) -> None:
        super().__init__()
        self.tuning = STANDARD
        frame, controls = panel()
        self.content.addWidget(frame)
        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.scale = combo(SCALES)
        self.string = string_picker()
        self.fret = spin(0, FRETS, 5)
        self.fret.setSpecialValueText("Open (0)")
        self.octaves = spin(1, 2, 1)
        form.addRow("Scale", self.scale)
        form.addRow("Starting string", self.string)
        form.addRow("Starting fret", self.fret)
        form.addRow("Octaves", self.octaves)
        controls.addLayout(form)

        self.title = label(style="question", wrap=True)
        self.content.addWidget(self.title)
        self.board_view = FretboardView(SCALE_LEGEND)
        self.board = self.board_view.board
        self.board.horizontal_min_height = DIAGRAM_HEIGHT
        self.options = BoardOptions(self.board, note_layers=False)
        self.content.addWidget(self.options)
        self.content.addWidget(self.board_view)
        self.details = label(wrap=True)
        self.content.addWidget(self.details)
        self.content.addStretch()

        self.scale.currentIndexChanged.connect(self.show_scale)
        self.string.currentIndexChanged.connect(self.show_scale)
        self.fret.valueChanged.connect(self.show_scale)
        self.octaves.valueChanged.connect(self.show_scale)
        self.board.clicked.connect(self.pick_start)

    def preferences(self, settings: Preferences) -> None:
        self.tuning = settings.tuning
        settings.apply_to(self.board)
        self.options.sync()
        show_string_names(self.string, self.tuning)
        self.show_scale()

    def pick_start(self, pos: Position) -> None:
        self.string.blockSignals(True)
        self.string.setCurrentIndex(self.string.findData(pos.string))
        self.string.blockSignals(False)
        self.fret.blockSignals(True)
        self.fret.setValue(pos.fret)
        self.fret.blockSignals(False)
        self.show_scale()

    def show_scale(self) -> None:
        start = Position(self.string.currentData(), self.fret.value())
        pattern = scale_pattern(self.tuning, self.scale.currentText(), start, self.octaves.value())
        if pattern is None:
            self.title.setText("No pattern fits this starting position")
            self.details.setText("Try an earlier fret, a lower string or fewer octaves.")
            focus_pattern(self.options, (start,))
            self.board.display({start: SCALE_ROOT})
        else:
            self.title.setText(scale_title(pattern, self.tuning))
            self.details.setText(display_pattern(self.options, pattern))
