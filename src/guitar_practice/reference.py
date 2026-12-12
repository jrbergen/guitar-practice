"""Interactive note, interval, scale and chord references."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QFormLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QSplitter,
    QVBoxLayout,
    QWidget,
)
from PySide6.QtCore import QSignalBlocker, Qt

from .chords import CATEGORIES, Chord, Voicing, grouped_chords
from .fretboard import CHORD_LEGEND, CYAN, ORANGE, FretboardView, Marker
from .music import FLATS, INTERVALS, SCALES, SHARPS, Position, frequency, positions
from .voicing_difficulty import voicing_difficulty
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
)


EXPLORER_LEGENDS = {
    "Inspect": ((Marker(), "Selected note"),),
    "All occurrences": ((Marker(), "Matching notes"),),
    "Octave relationships": ((Marker(), "Same pitch"), (Marker(color=CYAN), "Other octaves")),
    "Interval": ((Marker(), "Root note"), (Marker(color=CYAN), "Interval notes")),
    "Scale": ((Marker(), "Root note"), (Marker(color=CYAN), "Other scale notes")),
    "Chord shape": CHORD_LEGEND,
}


class Explorer(Page):
    def __init__(self) -> None:
        super().__init__()
        self.settings = Preferences()
        self.selected = Position(6, 0)
        self.groups: dict[Chord, tuple[Voicing, ...]] = {}
        frame, controls = panel()
        self.content.addWidget(frame)
        self.mode = combo(
            ("Inspect", "All occurrences", "Octave relationships", "Interval", "Scale", "Chord shape"),
            "All occurrences",
        )
        self.mode.setAccessibleName("Explorer mode")
        self.root = combo(SHARPS, "E")
        self.root.setAccessibleName("Root note")
        self.interval = combo(INTERVALS, "Perfect fifth")
        self.interval.setAccessibleName("Interval")
        self.scale = combo(SCALES)
        self.scale.setAccessibleName("Scale")
        self.chord_pick = combo(())
        self.chord_pick.setAccessibleName("Chord")
        self.shape_pick = combo(())
        self.shape_pick.setAccessibleName("Voicing")
        mode_row = row(label("Show"), self.mode, label("Root"), self.root)
        mode_row.setStretch(1, 1)
        mode_row.addStretch()
        controls.addLayout(mode_row)
        controls.addLayout(row(self.interval, self.scale, self.chord_pick, self.shape_pick))
        self.roots = check("Highlight roots", True)
        self.tones = check("Highlight other notes", True)
        markers_row = row(self.roots, self.tones)
        markers_row.addStretch()
        controls.addLayout(markers_row)
        self.board_view = FretboardView(EXPLORER_LEGENDS[self.mode.currentText()])
        self.board = self.board_view.board
        self.options = BoardOptions(self.board)
        self.content.addWidget(self.options)
        self.content.addWidget(self.board_view)
        info, description = panel()
        self.content.addWidget(info)
        self.detail = label(style="section", wrap=True)
        self.explain = label(style="muted", wrap=True)
        description.addWidget(self.detail)
        description.addWidget(self.explain)
        self.details = ChordDetails()
        description.addWidget(self.details)
        self.content.addStretch()
        self.board.clicked.connect(self.inspect)
        self.chord_pick.currentIndexChanged.connect(self.load_shapes)
        for widget in (self.mode, self.root, self.interval, self.scale, self.shape_pick):
            widget.currentIndexChanged.connect(self.refresh)
        for widget in (self.roots, self.tones):
            widget.toggled.connect(self.refresh)

    def preferences(self, settings: Preferences) -> None:
        self.settings = settings
        settings.apply_to(self.board)
        self.options.sync()
        remember = self.chord_pick.currentText()
        self.groups = grouped_chords(settings.tuning)
        self.chord_pick.blockSignals(True)
        self.chord_pick.clear()
        for chord in sorted(self.groups, key=lambda chord: chord.symbol):
            self.chord_pick.addItem(chord.symbol, chord)
        self.chord_pick.setCurrentText(remember)
        self.chord_pick.blockSignals(False)
        self.load_shapes()

    def inspect(self, pos: Position) -> None:
        self.selected = pos
        self.root.setCurrentIndex(self.settings.tuning.pitch(pos) % 12)
        self.refresh()

    def load_shapes(self) -> None:
        self.shape_pick.blockSignals(True)
        self.shape_pick.clear()
        for shape in self.groups.get(self.chord_pick.currentData(), ()):
            self.shape_pick.addItem(shape_label(shape), shape)
        self.shape_pick.blockSignals(False)
        self.refresh()

    def refresh(self) -> None:
        mode = self.mode.currentText()
        self.board_view.set_legend(EXPLORER_LEGENDS[mode])
        for widget, visible in (
            (self.interval, mode == "Interval"),
            (self.scale, mode == "Scale"),
            (self.chord_pick, mode == "Chord shape"),
            (self.shape_pick, mode == "Chord shape"),
            (self.details, mode == "Chord shape"),
        ):
            widget.setVisible(visible)
        self.root.setEnabled(mode in ("All occurrences", "Interval", "Scale"))
        tuning = self.settings.tuning
        selected = self.selected
        pitch = tuning.pitch(selected)
        root = self.root.currentIndex()
        self.detail.setText(
            f"{tuning.name_of(pitch)}  ·  String {selected.string} ({tuning.string_name(selected.string, False)})  "
            f"·  Fret {selected.fret}  ·  {frequency(pitch, self.settings.reference):.2f} Hz"
        )
        if mode == "Chord shape":
            shape = self.shape_pick.currentData()
            self.details.setVisible(shape is not None)
            if shape is None:
                self.board.display({})
                self.explain.setText("There are no validated chords for this tuning.")
                return
            self.board.chord(shape, tuning)
            self.details.show_shape(shape, tuning)
            self.explain.setText(
                f"{shape.chord.title}. A voicing orders the chord tones on the strings. "
                "The root names the chord, while the bass is the lowest sounding tone."
            )
            return
        descriptions = {
            "Inspect": "Each fret raises the open string by one semitone. Twelve semitones make one octave.",
            "All occurrences": f"Every {self.root.currentText()} shares a pitch class. Octaves and strings can differ.",
            "Octave relationships": "Octave equivalents share a note name and differ in pitch.",
            "Interval": f"{self.interval.currentText()} spans {self.interval.currentIndex()} semitones. "
            "The interval is shown in each available octave.",
            "Scale": f"The {self.scale.currentText().lower()} pattern repeats on every octave. "
            "Start from the root and follow the notes in pitch order.",
        }
        markers: dict[Position, Marker] = {}
        for pos in positions():
            value = tuning.pitch(pos)
            relative = (value - root) % 12
            is_root = relative == 0
            is_tone = False
            if mode == "Inspect":
                is_root = pos == selected
            elif mode == "Octave relationships":
                is_root = value == pitch
                is_tone = value != pitch and value % 12 == pitch % 12
            elif mode == "Interval":
                is_tone = relative == self.interval.currentIndex() % 12 and not is_root
            elif mode == "Scale":
                is_tone = relative in SCALES[self.scale.currentText()] and not is_root
            if (is_root and self.roots.isChecked()) or (is_tone and self.tones.isChecked()):
                markers[pos] = Marker(
                    "O" if not pos.fret else "",
                    ORANGE if is_root else CYAN,
                    note=tuning.name_of(value, False),
                )
        self.board.display(markers)
        self.explain.setText(descriptions[mode])


def shape_label(shape: Voicing) -> str:
    frets = " ".join("X" if stop.fret is None else str(stop.fret) for stop in shape.stops)
    return f"{shape.name}  [{frets}]"


class ChordLibrary(Page):
    SORT_ORDERS = ("Alphabetical", "Difficulty (incr.)", "Difficulty (decr.)")

    def __init__(self) -> None:
        super().__init__()
        self.settings = Preferences()
        self.groups: dict[Chord, tuple[Voicing, ...]] = {}
        self.current: Chord | None = None
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search by chord name, e.g. Am, F# or dominant")
        self.search.setAccessibleName("Search chords")
        self.filter = combo(("All categories", *CATEGORIES))
        self.filter.setAccessibleName("Filter chord category")
        self.content.addLayout(row(self.search, self.filter))
        split = QSplitter()
        split.setChildrenCollapsible(False)
        chord_picker = QWidget()
        picker_layout = QVBoxLayout(chord_picker)
        picker_layout.setContentsMargins(0, 0, 0, 0)
        self.sort_index = 0
        self.sort_button = button(self.SORT_ORDERS[self.sort_index])
        self.sort_button.setAccessibleName(f"Sort by: {self.sort_button.text()}")
        self.sort_button.setToolTip(
            "Click to cycle sort modes. Difficulty estimates the fretting effort "
            "of each chord’s first voicing."
        )
        self.sort_button.clicked.connect(self.cycle_sort_order)
        picker_layout.addWidget(label("Sort by:"))
        picker_layout.addWidget(self.sort_button)
        self.list = QListWidget()
        self.list.setAccessibleName("Chords")
        self.list.setMinimumWidth(112)
        self.list.setMinimumHeight(285)
        picker_layout.addWidget(self.list)
        split.addWidget(chord_picker)
        details = QWidget()
        layout = QVBoxLayout(details)
        layout.setContentsMargins(8, 0, 0, 0)
        self.title = label(style="section", wrap=True)
        layout.addWidget(self.title)
        self.primary = combo(())
        self.primary.setAccessibleName("Primary chord voicing")
        self.compare = combo(())
        self.compare.setAccessibleName("Compare against another voicing")
        form = QFormLayout()
        form.addRow("Voicing", self.primary)
        form.addRow("Compare", self.compare)
        layout.addLayout(form)
        self.board_view = FretboardView(CHORD_LEGEND)
        self.board = self.board_view.board
        self.board.show_marker_notes = True
        self.options = BoardOptions(self.board)
        self.options.marker_notes.setChecked(True)
        layout.addWidget(self.options)
        layout.addWidget(self.board_view)
        self.details = ChordDetails(show_about=True, show_voicing_about=True, show_difficulty=True)
        layout.addWidget(self.details)
        self.comparison, comparison_layout = panel()
        comparison_layout.addWidget(label("Comparison voicing", "section"))
        self.alt_details = ChordDetails(show_voicing_about=True, show_difficulty=True)
        comparison_layout.addWidget(self.alt_details)
        layout.addWidget(self.comparison)
        layout.addStretch()
        split.addWidget(details)
        split.setSizes([158, 690])
        split.setStretchFactor(1, 1)
        self.content.addWidget(split)
        self.content.addStretch()
        self.search.textChanged.connect(self.refresh)
        self.filter.currentIndexChanged.connect(self.refresh)
        self.list.currentItemChanged.connect(self.select_chord)
        self.primary.currentIndexChanged.connect(self.draw)
        self.compare.currentIndexChanged.connect(self.draw_comparison)

    def preferences(self, settings: Preferences) -> None:
        self.settings = settings
        settings.apply_to(self.board)
        self.options.sync()
        self.refresh()

    def refresh(self) -> None:
        filter_name = self.filter.currentText()
        self.groups = grouped_chords(
            self.settings.tuning, CATEGORIES if filter_name == "All categories" else (filter_name,)
        )
        self.update_chord_list()
        self.select_chord(self.list.currentItem())

    def cycle_sort_order(self) -> None:
        self.sort_index = (self.sort_index + 1) % len(self.SORT_ORDERS)
        order = self.SORT_ORDERS[self.sort_index]
        self.sort_button.setText(order)
        self.sort_button.setAccessibleName(f"Sort by: {order}")
        self.update_chord_list()
        self.list.scrollToTop()

    def update_chord_list(self) -> None:
        search = self.search.text().lower().replace("#", "♯").split()
        chords = sorted(self.groups, key=lambda chord: chord.symbol)
        order = self.SORT_ORDERS[self.sort_index]
        if order != "Alphabetical":
            chords.sort(
                key=lambda chord: voicing_difficulty(self.groups[chord][0]),
                reverse=order == "Difficulty (decr.)",
            )
        with QSignalBlocker(self.list):
            self.list.clear()
            index = 0
            for chord in chords:
                aliases = (SHARPS[chord.root], FLATS[chord.root].replace("♭", "b"), FLATS[chord.root])
                symbols = " ".join(
                    chord.symbol.replace(chord.root_name, spelling, 1) for spelling in aliases
                )
                searchable = f"{chord.symbol} {chord.title} {chord.quality} {symbols}".lower()
                if all(word in searchable for word in search):
                    item = QListWidgetItem(chord.symbol)
                    item.setData(Qt.ItemDataRole.UserRole, chord)
                    self.list.addItem(item)
                    if chord == self.current:
                        index = self.list.count() - 1
            self.list.setCurrentRow(index)

    def select_chord(
        self, item: QListWidgetItem | None, previous: QListWidgetItem | None = None
    ) -> None:
        self.current = None if item is None else item.data(Qt.ItemDataRole.UserRole)
        tuning = self.settings.tuning
        filtered = self.groups.get(self.current, ())
        all_shapes = grouped_chords(tuning).get(self.current, ())
        shapes = filtered + tuple(shape for shape in all_shapes if shape not in filtered)
        for control in (self.primary, self.compare):
            control.blockSignals(True)
            control.clear()
            if control is self.compare:
                control.addItem("Off")
            for shape in shapes:
                control.addItem(shape_label(shape), shape)
            control.blockSignals(False)
        self.primary.setEnabled(bool(shapes))
        self.compare.setEnabled(len(shapes) > 1)
        self.title.setText(
            f"{self.current.symbol}  ·  {self.current.title}" if self.current else "No matching chords"
        )
        self.draw()
        self.draw_comparison()

    def draw(self) -> None:
        shape = self.primary.currentData()
        self.details.setVisible(shape is not None)
        if shape is None:
            self.board.display({})
            return
        self.board.chord(shape, self.settings.tuning)
        focus_shape(self.options, shape)
        self.details.show_shape(shape, self.settings.tuning)

    def draw_comparison(self) -> None:
        shape = self.compare.currentData()
        self.comparison.setVisible(shape is not None)
        if shape:
            self.alt_details.show_shape(shape, self.settings.tuning)
