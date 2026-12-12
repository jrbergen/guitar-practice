"""Shared Qt composition, theme and chord notation widgets."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from math import ceil

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPalette, QPen, QResizeEvent
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from .chord_info import describe_chord
from .chords import Voicing
from .fretboard import Fretboard, Photo
from .music import FRETS, STANDARD, Tuning
from .scaling import UIScale
from .voicing_difficulty import difficulty_breakdown


@dataclass(frozen=True)
class Preferences:
    tuning: Tuning = STANDARD
    reference: float = 440
    theme: str = "Dark"
    vertical: bool = False
    player: bool = True
    photo: Photo | None = None
    scale: UIScale = UIScale()

    def apply_to(self, board: Fretboard, photo: bool = True) -> None:
        board.configure(self.tuning, self.vertical, self.player, self.photo if photo else None)


def apply_theme(app: QApplication, theme: str, scale: UIScale) -> None:
    dark = theme == "Dark"
    bg, panel, field, border, text, dim, accent, hover = (
        ("#15171c", "#1d2027", "#191c22", "#363b46", "#f0ecea", "#b3b0bb", "#ffba72", "#30333d")
        if dark
        else ("#f1ede8", "#fffdfa", "#f8f4ef", "#d9d0c8", "#251e23", "#655b63", "#a84d14", "#f0e2d5")
    )
    palette = QPalette()
    for role, value in {
        QPalette.ColorRole.Window: bg,
        QPalette.ColorRole.Base: field,
        QPalette.ColorRole.AlternateBase: panel,
        QPalette.ColorRole.Button: panel,
        QPalette.ColorRole.Mid: border,
        QPalette.ColorRole.WindowText: text,
        QPalette.ColorRole.Text: text,
        QPalette.ColorRole.ButtonText: text,
        QPalette.ColorRole.Highlight: accent,
        QPalette.ColorRole.HighlightedText: bg,
        QPalette.ColorRole.PlaceholderText: dim,
    }.items():
        palette.setColor(role, QColor(value))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText, QPalette.ColorRole.WindowText):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor(dim))
    app.setPalette(palette)
    font = QFont("Inter")
    font.setPointSizeF(10 * scale.font_factor)
    app.setFont(font)
    px, text_px = scale.pixels, scale.text_pixels
    app.setStyleSheet(f"""
        QWidget {{ color: {text}; }}
        QMainWindow, QDialog {{ background: {bg}; }}
        QScrollArea {{ background: transparent; border: 0; }}
        QFrame#sidebar, QFrame#panel {{
            background: {panel}; border: 1px solid {border}; border-radius: {px(12)}px;
        }}
        QLabel#brand {{ font-size: {text_px(19)}px; font-weight: 750; }}
        QLabel#title {{ font-size: {text_px(29)}px; font-weight: 750; }}
        QLabel#question {{ font-size: {text_px(32)}px; font-weight: 730; }}
        QLabel#section {{ font-size: {text_px(16)}px; font-weight: 700; }}
        QLabel#chordAboutHeading {{ font-size: {text_px(14)}px; font-weight: 700; }}
        QLabel#chordAboutText {{ font-size: {text_px(12)}px; color: {dim}; }}
        QLabel#metric {{ font-size: {text_px(27)}px; font-weight: 740; color: {accent}; }}
        QLabel#muted {{ color: {dim}; }}
        QLabel#status {{ color: {accent}; }}
        QPushButton, QComboBox, QLineEdit, QSpinBox, QDoubleSpinBox, QPlainTextEdit, QListWidget {{
            background: {field}; border: 1px solid {border}; border-radius: {px(7)}px;
            padding: {px(6)}px {px(9)}px;
            selection-background-color: {hover}; selection-color: {text};
        }}
        QPushButton {{ padding: {px(8)}px {px(13)}px; font-weight: 600; }}
        QPushButton:hover, QComboBox:hover {{ background: {hover}; }}
        QPushButton:focus, QComboBox:focus, QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
            border: 1px solid {accent};
        }}
        QPushButton:disabled {{ color: {dim}; }}
        QPushButton#primary {{ background: {accent}; color: {"#251710" if dark else "#ffffff"}; border-color: {accent}; }}
        QPushButton#primary:hover {{ background: {"#ffd19d" if dark else "#863807"}; }}
        QPushButton#nav {{
            text-align: left; background: transparent; border-color: transparent; padding: {px(10)}px {px(12)}px;
        }}
        QPushButton#nav:checked {{ background: {hover}; color: {accent}; border-color: {border}; }}
        QPushButton#nav:hover {{ background: {hover}; }}
        QPushButton#viewToggle:checked {{ background: {hover}; color: {accent}; border-color: {accent}; }}
        QCheckBox {{ spacing: {px(7)}px; padding: {px(3)}px 0; }}
        QCheckBox::indicator {{ width: {px(13)}px; height: {px(13)}px; }}
        QHeaderView::section {{ background: {panel}; border: 0; padding: {px(7)}px; }}
        QTableWidget {{ background: {field}; alternate-background-color: {panel}; gridline-color: {border}; border: 0; }}
        QProgressBar {{ border: 0; background: {border}; border-radius: {px(3)}px; }}
        QProgressBar::chunk {{ background: {accent}; border-radius: {px(3)}px; }}
        QSlider::groove:horizontal {{ height: {px(5)}px; background: {border}; border-radius: {px(2)}px; }}
        QSlider::handle:horizontal {{
            width: {px(16)}px; margin: -{px(5)}px 0;
            border: 1px solid {field}; border-radius: {px(8)}px; background: {accent};
        }}
        QSlider:focus {{ border: 1px solid {accent}; border-radius: {px(4)}px; }}
        QToolTip {{ background: {panel}; color: {text}; border: 1px solid {border}; padding: {px(4)}px; }}
    """)


def label(text: str = "", style: str = "", wrap: bool = False) -> QLabel:
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setObjectName(style)
    widget.setWordWrap(wrap)
    return widget


def button(text: str, primary: bool = False) -> QPushButton:
    widget = QPushButton(text)
    widget.setObjectName("primary" if primary else "")
    return widget


def combo(items: Iterable[str], current: str = "") -> QComboBox:
    widget = QComboBox()
    widget.addItems(list(items))
    if current:
        widget.setCurrentText(current)
    return widget


def spin(minimum: int, maximum: int, value: int, suffix: str = "") -> QSpinBox:
    widget = QSpinBox()
    widget.setRange(minimum, maximum)
    widget.setValue(value)
    widget.setSuffix(suffix)
    return widget


def check(text: str, checked: bool = False) -> QCheckBox:
    widget = QCheckBox(text)
    widget.setChecked(checked)
    return widget


def row(*widgets: QWidget) -> QHBoxLayout:
    layout = QHBoxLayout()
    layout.setSpacing(9)
    for widget in widgets:
        layout.addWidget(widget)
    return layout


def panel() -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setObjectName("panel")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(15, 13, 15, 13)
    layout.setSpacing(9)
    return frame, layout


class Page(QScrollArea):
    def __init__(self) -> None:
        super().__init__()
        self.setWidgetResizable(True)
        self.body = QWidget()
        self.body.setAutoFillBackground(False)
        self.content = QVBoxLayout(self.body)
        self.content.setContentsMargins(2, 2, 10, 8)
        self.content.setSpacing(14)
        self.setWidget(self.body)

    def preferences(self, settings: Preferences) -> None:
        pass

    def set_ui_scale(self, scale: UIScale) -> None:
        px = scale.pixels
        self.content.setContentsMargins(px(2), px(2), px(10), px(8))
        self.content.setSpacing(px(14))
        for frame in self.body.findChildren(QFrame, "panel"):
            layout = frame.layout()
            layout.setContentsMargins(px(15), px(13), px(15), px(13))
            layout.setSpacing(px(9))

    def refresh(self) -> None:
        pass


class BoardOptions(QWidget):
    """Local viewport and layer controls for an instrument view."""

    def __init__(self, board: Fretboard, note_layers: bool = True) -> None:
        super().__init__()
        self.board = board
        self.partial_range = (0, 5)
        self.has_user_region = False
        self.a, self.b = spin(0, FRETS, 0), spin(0, FRETS, FRETS)
        self.a.setAccessibleName("First visible fret")
        self.b.setAccessibleName("Last visible fret")
        self.notes = check("All notes")
        self.marker_notes = check("Marker notes")
        self.orientation = self._toggle("Horizontal", "Switch between horizontal and vertical view")
        self.perspective = self._toggle("Player view", "Switch between player and front view")
        self.full = self._toggle("Full neck", "Switch between the full neck and a fret range")
        self.string_labels = check("Strings", True)
        self.fret_labels = check("Frets", True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        first = row(
            label("Visible frets"), self.a, label("to"), self.b, self.orientation, self.perspective
        )
        first.addWidget(self.full)
        first.addStretch()
        layout.addLayout(first)
        layers = row(self.string_labels, self.fret_labels)
        if note_layers:
            layers.addWidget(self.notes)
            layers.addWidget(self.marker_notes)
        else:
            self.notes.hide()
            self.marker_notes.hide()
        layers.addStretch()
        layout.addLayout(layers)
        self.set_region(board.minimum, board.maximum)
        self.sync()
        self.a.valueChanged.connect(self._edit_region)
        self.b.valueChanged.connect(self._edit_region)
        self.full.toggled.connect(self._toggle_full)
        self.orientation.toggled.connect(self._view)
        self.perspective.toggled.connect(self._view)
        for option in (self.notes, self.marker_notes, self.string_labels, self.fret_labels):
            option.toggled.connect(self._layers)

    @staticmethod
    def _toggle(text: str, tooltip: str) -> QPushButton:
        control = button(text)
        control.setObjectName("viewToggle")
        control.setCheckable(True)
        control.setToolTip(tooltip)
        return control

    def _edit_region(self) -> None:
        first, last = self.a.value(), self.b.value()
        if first > last:
            first = last = first if self.sender() is self.a else last
        self.has_user_region = True
        self.set_region(first, last)

    def _toggle_full(self, full: bool) -> None:
        self.has_user_region = True
        self._show_region(*((0, FRETS) if full else self.partial_range))

    def set_region(self, first: int, last: int) -> None:
        full = (first, last) == (0, FRETS)
        if not full:
            self.partial_range = (first, last)
        self.full.blockSignals(True)
        self.full.setChecked(full)
        self.full.blockSignals(False)
        self._show_region(first, last)

    def fit_frets(self, frets: Iterable[int]) -> None:
        if self.full.isChecked():
            return
        first, last = self.partial_range
        needed = tuple(frets)
        if needed:
            low, high = min(needed), max(needed)
            span = max(last - first, high - low)
            first = min(max(first, high - span), low)
            last = first + span
        self._show_region(first, last)

    def _show_region(self, first: int, last: int) -> None:
        for widget, value in ((self.a, first), (self.b, last)):
            widget.blockSignals(True)
            widget.setValue(value)
            widget.blockSignals(False)
        self.board.region(first, last)

    def _view(self) -> None:
        self.board.configure(
            self.board.tuning,
            self.orientation.isChecked(),
            not self.perspective.isChecked(),
            self.board.photo,
        )
        self._view_labels()

    def sync(self) -> None:
        for control, checked in (
            (self.orientation, self.board.vertical),
            (self.perspective, not self.board.player),
        ):
            control.blockSignals(True)
            control.setChecked(checked)
            control.blockSignals(False)
        self._view_labels()

    def _view_labels(self) -> None:
        self.orientation.setText("Vertical" if self.orientation.isChecked() else "Horizontal")
        self.perspective.setText("Front view" if self.perspective.isChecked() else "Player view")

    def _layers(self) -> None:
        self.board.show_notes = self.notes.isChecked()
        self.board.show_marker_notes = self.marker_notes.isChecked()
        self.board.show_strings = self.string_labels.isChecked()
        self.board.show_frets = self.fret_labels.isChecked()
        self.board.update()


def focus_shape(options: BoardOptions, voicing: Voicing) -> None:
    frets = [p.fret for p in voicing.played if p.fret]
    first = min(frets, default=1)
    last = max(frets, default=4)
    options.set_region(
        0 if first <= 4 or any(p.fret == 0 for p in voicing.played) else first - 1,
        min(FRETS, max(4, last + 1)),
    )


class ChordDiagram(QWidget):
    """Conventional vertical chord diagram with evenly spaced frets."""

    def __init__(self) -> None:
        super().__init__()
        self.voicing: Voicing | None = None
        self.ui_scale = UIScale()
        self.setMinimumSize(142, 138)
        self.setMaximumWidth(185)
        self.setAccessibleName("Chord diagram")

    def set_ui_scale(self, scale: UIScale) -> None:
        self.ui_scale = scale
        factor = max(scale.factor, scale.font_factor)
        self.setMinimumSize(round(142 * factor), round(138 * factor))
        self.setMaximumWidth(round(185 * factor))
        self.update()

    def paintEvent(self, event: object) -> None:
        if self.voicing is None:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        scale = self.ui_scale
        factor = max(scale.factor, scale.font_factor)
        painter.scale(factor, factor)
        font = QFont(self.font())
        font.setPointSizeF(10 * scale.font_factor / factor)
        painter.setFont(font)
        ink = self.palette().text().color()
        accent = self.palette().highlight().color()
        bg = self.palette().base().color()
        chord = self.voicing
        frets = [p.fret for p in chord.played if p.fret]
        first = min(frets, default=1)
        first = 1 if first <= 2 else first
        rows = max(4, max(frets, default=4) - first + 1)
        step = 18
        left = (self.width() / factor - 5 * step) / 2
        top = 27.0
        bottom = top + rows * step
        for i in range(6):
            painter.setPen(QPen(ink, 1))
            x = left + i * step
            painter.drawLine(QPointF(x, top), QPointF(x, bottom))
        for i in range(rows + 1):
            y = top + i * step
            painter.setPen(QPen(ink, 3 if i == 0 and first == 1 else 1))
            painter.drawLine(QPointF(left, y), QPointF(left + 5 * step, y))
        if first > 1:
            painter.drawText(QRectF(0, top, left - 4, step), Qt.AlignmentFlag.AlignCenter, str(first))
        if chord.barre:
            b = chord.barre
            y = top + (b.fret - first + 0.5) * step
            painter.setPen(QPen(accent, 13, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawLine(
                QPointF(left + (6 - b.low_string) * step, y),
                QPointF(left + (6 - b.high_string) * step, y),
            )
        for stop in chord.stops:
            x = left + (6 - stop.string) * step
            if stop.fret:
                y = top + (stop.fret - first + 0.5) * step
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(accent)
                painter.drawEllipse(QPointF(x, y), 7, 7)
                painter.setPen(bg)
                painter.drawText(
                    QRectF(x - 8, y - 10, 16, 20), Qt.AlignmentFlag.AlignCenter, stop.finger
                )
            else:
                painter.setPen(ink)
                painter.drawText(
                    QRectF(x - 8, top - 22, 16, 18),
                    Qt.AlignmentFlag.AlignCenter,
                    "X" if stop.fret is None else "O",
                )


class DifficultyBar(QWidget):
    COLORS = ("#77caff", "#69cb83", "#edcc53", "#f3984d", "#ef646c")

    def __init__(self, name: str) -> None:
        super().__init__()
        self.level = 0
        self.setAccessibleName(name)
        self.set_ui_scale(UIScale())

    def set_ui_scale(self, scale: UIScale) -> None:
        self.setFixedSize(scale.pixels(69), scale.pixels(9))

    def set_level(self, level: int) -> None:
        self.level = level
        self.setAccessibleDescription(f"{level} out of 5")
        self.update()

    def paintEvent(self, event: object) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        empty = self.palette().color(QPalette.ColorRole.Mid)
        segment = self.width() / 5
        gap = segment * 0.22
        for index, color in enumerate(self.COLORS):
            painter.setBrush(QColor(color) if index < self.level else empty)
            rect = QRectF(index * segment, 0, segment - gap, self.height())
            painter.drawRoundedRect(rect, gap / 2, gap / 2)


class VoicingDifficulty(QWidget):
    # Each factor uses its own fixed scale. Moving the list filters cannot change a rating.
    FACTORS = (
        ("Finger stretch", "stretch", 0.65, "Spread along the neck and across the strings."),
        ("Finger crowding", "crowding", 0.13, "Fingertips that need to fit close together."),
        ("Finger coordination", "coordination", 0.32, "Finger angles, independent movement and thumb placement."),
        ("Barre width", "barre_width", 0.45, "How many strings the barre spans."),
        ("Reach from barre", "barre_reach", 0.48, "How far the other fingers reach from the barre."),
        ("Fretting pressure", "pressure", 1.10, "Estimated effort to keep the notes ringing."),
    )

    def __init__(self) -> None:
        super().__init__()
        layout = QGridLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(label("Voicing difficulty", "chordAboutHeading"), 0, 0, 1, 3)
        self.bars: dict[str, DifficultyBar] = {}
        self.values: dict[str, QLabel] = {}
        for index, (name, factor, _, tip) in enumerate(self.FACTORS, start=1):
            title = label(name, "chordAboutText")
            title.setToolTip(tip)
            self.bars[factor] = bar = DifficultyBar(name)
            self.values[factor] = value = label(style="chordAboutText")
            layout.addWidget(title, index, 0)
            layout.addWidget(bar, index, 1)
            layout.addWidget(value, index, 2)

    def set_ui_scale(self, scale: UIScale) -> None:
        self.layout().setHorizontalSpacing(scale.pixels(6))
        self.layout().setVerticalSpacing(scale.pixels(3))
        for bar in self.bars.values():
            bar.set_ui_scale(scale)

    def show_shape(self, shape: Voicing) -> None:
        breakdown = difficulty_breakdown(shape)
        for _, factor, step, tip in self.FACTORS:
            level = min(5, ceil(round(getattr(breakdown, factor) / step, 8)))
            self.bars[factor].set_level(level)
            self.bars[factor].setToolTip(f"{tip} {level} out of 5.")
            self.values[factor].setText(f"{level}/5")


class ChordDetails(QWidget):
    def __init__(
        self, *, show_about: bool = False, show_voicing_about: bool = False,
        show_difficulty: bool = False,
    ) -> None:
        super().__init__()
        self.diagram = ChordDiagram()
        self.technique = label(style="muted", wrap=True)
        self.notes = label(wrap=True)
        self.strum = label(wrap=True)
        self.tab = label()
        self.tab.setFont(QFont("monospace", 10))
        details = QVBoxLayout()
        details.addWidget(self.notes)
        details.addWidget(self.strum)
        details.addWidget(self.technique)
        about_layout = QVBoxLayout() if show_difficulty else details
        self.about = None
        if show_about:
            if not show_difficulty:
                details.addSpacing(6)
            heading_style = "chordAboutHeading" if show_voicing_about else "section"
            body_style = "chordAboutText" if show_voicing_about else "muted"
            about_layout.addWidget(label("About this chord", heading_style))
            self.about = label(style=body_style, wrap=True)
            about_layout.addWidget(self.about)
        self.voicing_about = None
        if show_voicing_about:
            if not show_difficulty or show_about:
                about_layout.addSpacing(6)
            about_layout.addWidget(label("About this voicing", "chordAboutHeading"))
            self.voicing_about = label(style="chordAboutText", wrap=True)
            about_layout.addWidget(self.voicing_about)
        details.addStretch()
        self.notation_layout = row(self.diagram, self.tab)
        self.notation_layout.addLayout(details, 1)
        self.difficulty_panel = VoicingDifficulty() if show_difficulty else None
        self.about_row = None
        if self.difficulty_panel is not None:
            about_layout.addStretch()
            self.about_row = QHBoxLayout()
            self.about_row.addLayout(about_layout, 1)
            self.about_row.addWidget(self.difficulty_panel, 0, Qt.AlignmentFlag.AlignTop)
            layout = QVBoxLayout()
            layout.setContentsMargins(0, 0, 0, 0)
            layout.addLayout(self.notation_layout)
            layout.addLayout(self.about_row)
            self.setLayout(layout)
        else:
            self.setLayout(self.notation_layout)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)

    def set_ui_scale(self, scale: UIScale) -> None:
        font = QFont("monospace")
        font.setPointSizeF(10 * scale.font_factor)
        self.tab.setFont(font)
        self.layout().setSpacing(scale.pixels(9))
        self.notation_layout.setSpacing(scale.pixels(9))
        self.diagram.set_ui_scale(scale)
        if self.difficulty_panel is not None:
            self.about_row.setSpacing(scale.pixels(18))
            self.difficulty_panel.set_ui_scale(scale)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if self.difficulty_panel is not None and event.size().width() != event.oldSize().width():
            self._fit_difficulty_details()

    def event(self, event: QEvent) -> bool:
        handled = super().event(event)
        if event.type() == QEvent.Type.LayoutRequest and self.difficulty_panel is not None:
            self._fit_difficulty_details()
        return handled

    def _fit_difficulty_details(self) -> None:
        # Reserve the wrapped text height inside the library's scroll area.
        layout = self.layout()
        width = max(self.width(), layout.minimumSize().width())
        height = max(layout.minimumSize().height(), layout.totalHeightForWidth(width))
        self.setMinimumHeight(height)

    def show_shape(self, shape: Voicing, tuning: Tuning) -> None:
        self.diagram.voicing = shape
        self.diagram.update()
        chord = shape.chord
        notes = "  ·  ".join(
            f"{chord.tone_name((chord.root + interval) % 12)} ({degree})"
            for interval, degree in chord.tones
        )
        self.notes.setText(f"Root {chord.root_name}   |   {notes}")
        sounding = ", ".join(str(stop.string) for stop in shape.stops if stop.fret is not None)
        muted = ", ".join(str(stop.string) for stop in shape.stops if stop.fret is None)
        b = shape.barre
        barre = (
            f"   ·   Finger {b.finger} barre, fret {b.fret}, strings {b.low_string}–{b.high_string}"
            if b
            else ""
        )
        self.strum.setText(
            f"Play strings {sounding}" + (f"   ·   Mute {muted}" if muted else "") + barre
        )
        self.technique.setText(shape.technique)
        if self.about is not None:
            self.about.setText(describe_chord(chord))
        if self.voicing_about is not None:
            self.voicing_about.setText(shape.about)
        if self.difficulty_panel is not None:
            self.difficulty_panel.show_shape(shape)
        self.tab.setText(
            "\n".join(
                f"{tuning.string_name(stop.string, False):<2} {line[2:]}"
                for stop, line in zip(reversed(shape.stops), shape.tab.splitlines(), strict=True)
            )
        )
