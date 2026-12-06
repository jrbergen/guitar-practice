"""QPainter instrument view, reusable across practice, reference and progress."""

from __future__ import annotations

from dataclasses import dataclass
from html import escape
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QImage,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
    QTransform,
)
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .chords import Barre, Voicing
from .geometry import GAUGES, INLAYS, SCALE, Viewport, cell, edge, hit, point, string_y, wire
from .music import FRETS, STANDARD, STRINGS, Position, Tuning
from .scaling import UIScale

ORANGE = "#f4ab58"
CYAN = "#8cd9d2"


@dataclass(frozen=True)
class Marker:
    label: str = ""
    color: str = ORANGE
    finger: bool = False
    note: str = ""


MUTED_MARKER = Marker("X", "#bbb4c3")
GUESS_MARKER = Marker("?", "#c2aaff")
Legend = tuple[tuple[Marker, str], ...]
CHORD_LEGEND: Legend = (
    (Marker(), "Root note"),
    (Marker(color=CYAN), "Other chord note"),
    (MUTED_MARKER, "Skip string"),
)
NOTE_LEGEND: Legend = (
    (Marker(), "Answer"),
    (Marker(color=CYAN), "Prompt note"),
    (GUESS_MARKER, "Your guess"),
)


@dataclass(frozen=True)
class Photo:
    path: str
    landmarks: tuple[tuple[float, float], ...]

    def image_and_transform(self) -> tuple[QImage, QTransform] | None:
        image = QImage(self.path)
        if image.isNull() or len(self.landmarks) != 4:
            return None
        if not self._valid_quad():
            return None
        source = QPolygonF([QPointF(x * image.width(), y * image.height()) for x, y in self.landmarks])
        stop = wire(FRETS)
        target = QPolygonF(
            [
                QPointF(0, string_y(6, 0)),
                QPointF(stop, string_y(6, stop)),
                QPointF(stop, string_y(1, stop)),
                QPointF(0, string_y(1, 0)),
            ]
        )
        transform = QTransform()
        if not QTransform.quadToQuad(source, target, transform):
            return None
        return image, transform

    def _valid_quad(self) -> bool:
        if any(not (0 <= x <= 1 and 0 <= y <= 1) for x, y in self.landmarks):
            return False
        loop = self.landmarks + self.landmarks[:2]
        turns = [
            (bx - ax) * (cy - by) - (by - ay) * (cx - bx)
            for (ax, ay), (bx, by), (cx, cy) in zip(loop, loop[1:], loop[2:])
        ]
        return all(turn > 1e-6 for turn in turns) or all(turn < -1e-6 for turn in turns)


def chord_markers(voicing: Voicing, tuning: Tuning) -> tuple[dict[Position, Marker], tuple[int, ...]]:
    markers: dict[Position, Marker] = {}
    muted = []
    for stop in voicing.stops:
        if (pos := stop.position) is None:
            muted.append(stop.string)
            continue
        pitch = tuning.pitch(pos)
        root = pitch % 12 == voicing.chord.root
        markers[pos] = Marker(
            stop.finger if pos.fret else "O",
            ORANGE if root else CYAN,
            bool(pos.fret),
            voicing.chord.tone_name(pitch % 12),
        )
    return markers, tuple(muted)


class Fretboard(QWidget):
    clicked = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("fretboard")
        self.setAccessibleName("Guitar fretboard")
        self.ui_scale = UIScale()
        self.horizontal_min_height = 195
        self.setMinimumSize(250, self.horizontal_min_height)
        self.setMouseTracking(True)
        self.tuning = STANDARD
        self.minimum, self.maximum = 0, FRETS
        self.vertical = False
        self.player = True
        self.show_notes = False
        self.show_marker_notes = False
        self.show_strings = True
        self.show_frets = True
        self.markers: dict[Position, Marker] = {}
        self.muted: tuple[int, ...] = ()
        self.barre: Barre | None = None
        self.heat: dict[Position, QColor] = {}
        self.heat_mode = False
        self.hover: Position | None = None
        self._photo: Photo | None = None
        self._photo_data: tuple[QImage, QTransform] | None = None

    @property
    def photo(self) -> Photo | None:
        return self._photo

    def sizeHint(self) -> QSize:
        px = self.ui_scale.pixels
        if self.vertical:
            return QSize(px(500), px(530))
        return QSize(px(860), px(326 if (self.minimum, self.maximum) == (0, FRETS) else 245))

    def set_ui_scale(self, scale: UIScale) -> None:
        self.ui_scale = scale
        self.update_size()

    def update_size(self) -> None:
        px = self.ui_scale.pixels
        self.setMinimumSize(px(250), px(460 if self.vertical else self.horizontal_min_height))
        self.updateGeometry()
        self.update()

    @property
    def viewport(self) -> Viewport:
        return Viewport(
            self.width(), self.height(), self.minimum, self.maximum, self.vertical, self.player
        )

    def configure(self, tuning: Tuning, vertical: bool, player: bool, photo: Photo | None) -> None:
        self.tuning, self.vertical, self.player = tuning, vertical, player
        if self._photo != photo:
            self._photo = photo
            self._photo_data = photo.image_and_transform() if photo else None
        self.update_size()

    def region(self, minimum: int = 0, maximum: int = FRETS) -> None:
        if (minimum, maximum) != (self.minimum, self.maximum):
            self.minimum, self.maximum = minimum, maximum
            self.updateGeometry()
        self.update()

    def display(
        self, markers: dict[Position, Marker], muted: tuple[int, ...] = (), barre: Barre | None = None
    ) -> None:
        self.markers, self.muted, self.barre = markers, muted, barre
        self.update()

    def chord(self, voicing: Voicing, tuning: Tuning) -> None:
        markers, muted = chord_markers(voicing, tuning)
        self.display(markers, muted, voicing.barre)

    def _at(self, x: float, y: float) -> QPointF:
        return QPointF(*self.viewport.project(x, y))

    def _model_transform(self) -> QTransform:
        origin = self._at(0, 0)
        right = self._at(1, 0) - origin
        down = self._at(0, 1) - origin
        return QTransform(right.x(), right.y(), down.x(), down.y(), origin.x(), origin.y())

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        pos = hit(
            *self.viewport.unproject(event.position().x(), event.position().y()),
            self.minimum,
            self.maximum,
        )
        if pos != self.hover:
            self.hover = pos
            self.setCursor(Qt.CursorShape.PointingHandCursor if pos else Qt.CursorShape.ArrowCursor)
            self.update()

    def leaveEvent(self, event: object) -> None:
        self.hover = None
        self.update()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            pos = hit(
                *self.viewport.unproject(event.position().x(), event.position().y()),
                self.minimum,
                self.maximum,
            )
            if pos is not None:
                self.clicked.emit(pos)

    def paintEvent(self, event: object) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        area = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        base = self.palette().base().color()
        edge_color = self.palette().mid().color()
        painter.setPen(QPen(edge_color, 1))
        painter.setBrush(base)
        painter.drawRoundedRect(area, 12, 12)
        clip = QPainterPath()
        clip.addRoundedRect(area.adjusted(1, 1, -1, -1), 11, 11)
        painter.setClipPath(clip)
        painter.save()
        model = self._model_transform()
        painter.setWorldTransform(model)
        if self._photo_data is not None and not self.heat_mode:
            image, alignment = self._photo_data
            painter.setWorldTransform(alignment * model)
            painter.drawImage(0, 0, image)
        else:
            self._instrument(painter)
        painter.restore()
        self._labels_and_overlays(painter)

    def _instrument(self, painter: QPainter) -> None:
        full = (self.minimum, self.maximum) == (0, FRETS)
        end = wire(FRETS)
        if full:
            self._body(painter, end)
            self._head(painter)

        first = 0 if self.minimum == 0 else cell(self.minimum)[0] - 7
        last = end if full else min(end, wire(self.maximum) + 16)
        outline = QPolygonF(
            [
                QPointF(first, -edge(first)),
                QPointF(last, -edge(last)),
                QPointF(last, edge(last)),
                QPointF(first, edge(first)),
            ]
        )
        wood = QLinearGradient(0, -70, 0, 70)
        for t, color in (
            (0, "#302128"),
            (0.24, "#4c3538"),
            (0.52, "#3b282c"),
            (0.77, "#4b3236"),
            (1, "#281d23"),
        ):
            wood.setColorAt(t, QColor(color))
        painter.setPen(QPen(QColor("#c1b6a4"), 2.2))
        painter.setBrush(wood)
        painter.drawPolygon(outline)

        for fraction in (-0.77, -0.43, -0.17, 0.08, 0.28, 0.59, 0.82):
            painter.setPen(QPen(QColor(177, 108, 91, 29), 0.7))
            painter.drawLine(
                QPointF(first, edge(first) * fraction), QPointF(last, edge(last) * fraction)
            )
        for fret in INLAYS:
            if self.minimum <= fret <= self.maximum:
                a, b = cell(fret)
                x = b - (b - a) * 0.13
                y = edge(x)
                left = a + (b - a) * 0.18
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor("#e6dfce"))
                painter.drawPolygon(
                    QPolygonF(
                        [
                            QPointF(left, -y * 0.91),
                            QPointF(x, -y * 0.91),
                            QPointF(x, y * 0.74),
                            QPointF(x - (x - left) * 0.27, -y * 0.02),
                            QPointF(x - (x - left) * 0.50, -y * 0.41),
                            QPointF(x - (x - left) * 0.65, -y * 0.24),
                        ]
                    )
                )
        if self.heat_mode:
            for pos, color in self.heat.items():
                if self.minimum <= pos.fret <= self.maximum:
                    a, b = cell(pos.fret)
                    x, y = point(pos)
                    height = (edge(x) * 2 - 13 * 2.35) / 5
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(color)
                    painter.drawRoundedRect(
                        QRectF(a + 0.8, y - height * 0.44, b - a - 1.6, height * 0.88), 2, 2
                    )

        for fret in range(self.minimum, self.maximum + 1):
            x = wire(fret)
            pen = QPen(QColor("#ddd3bc" if fret == 0 else "#bbb8b1"), 4 if fret == 0 else 1.5)
            painter.setPen(pen)
            painter.drawLine(QPointF(x, -edge(x)), QPointF(x, edge(x)))
        for string, gauge in zip(STRINGS, GAUGES, strict=True):
            ends = SCALE if full else last
            painter.setPen(QPen(QColor("#20191a"), gauge * 0.055 + 0.7))
            painter.drawLine(
                QPointF(first, string_y(string, first) + 1.2),
                QPointF(ends, string_y(string, ends) + 1.2),
            )
            painter.setPen(QPen(QColor("#d5c7aa" if string >= 4 else "#f2e8d7"), gauge * 0.057 + 0.45))
            painter.drawLine(
                QPointF(first, string_y(string, first)), QPointF(ends, string_y(string, ends))
            )

    def _head(self, painter: QPainter) -> None:
        head = QPainterPath(QPointF(0, -edge(0)))
        head.cubicTo(-18, -50, -29, -79, -41, -96)
        head.lineTo(-157, -53)
        head.lineTo(-171, -25)
        head.cubicTo(-103, -23, -56, 1, -33, 54)
        head.cubicTo(-20, 51, -12, 49, 0, edge(0))
        head.closeSubpath()
        painter.setPen(QPen(QColor("#6b6f78"), 1.6))
        painter.setBrush(QColor("#15171c"))
        painter.drawPath(head)
        for index, string in enumerate(STRINGS):
            x, y = -44 - index * 19, -64 + index * 7
            painter.setPen(QPen(QColor("#b2b4bc"), GAUGES[index] * 0.04 + 0.45))
            painter.drawLine(QPointF(x, y), QPointF(0, string_y(string, 0)))
            painter.setBrush(QColor("#aeb0b6"))
            painter.setPen(QPen(QColor("#34353a"), 1.0))
            painter.drawEllipse(QPointF(x, y), 5, 5)
            painter.drawRoundedRect(QRectF(x - 5, y - 18, 12, 7), 2, 2)

    def _body(self, painter: QPainter, start: float) -> None:
        body = QPainterPath(QPointF(start - 58, -edge(start)))
        body.cubicTo(start - 22, -85, start - 34, -127, start - 129, -119)
        body.cubicTo(start - 92, -190, start + 35, -136, start + 83, -151)
        body.cubicTo(start + 147, -176, start + 204, -188, start + 243, -147)
        body.cubicTo(start + 279, -105, start + 278, 58, start + 259, 118)
        body.cubicTo(start + 233, 194, start + 149, 187, start + 65, 145)
        body.cubicTo(start + 15, 115, start - 14, 177, start - 64, 124)
        body.cubicTo(start + 2, 132, start + 10, 78, start - 22, edge(start))
        body.closeSubpath()
        lacquer = QLinearGradient(start, -180, start + 205, 176)
        for t, color in ((0, "#20232a"), (0.25, "#0b0c10"), (0.55, "#171a21"), (1, "#07090d")):
            lacquer.setColorAt(t, QColor(color))
        painter.setPen(QPen(QColor("#555a65"), 2))
        painter.setBrush(lacquer)
        painter.drawPath(body)
        for x, width in ((start + 18, 34), (start + 79, 16), (start + 121, 34), (SCALE - 5, 26)):
            painter.setPen(QPen(QColor("#555960"), 1.1))
            painter.setBrush(QColor("#55585e" if x >= SCALE - 5 else "#22252a"))
            painter.drawRoundedRect(QRectF(x, -69, width, 138), 5, 5)
            for s in STRINGS:
                for dx in (0.3, 0.7) if width == 34 else (0.5,):
                    painter.setBrush(QColor("#999ba0"))
                    painter.drawEllipse(QPointF(x + width * dx, string_y(s, SCALE)), 2.1, 2.2)
        for x, y in ((596, 111), (644, 136)):
            painter.setBrush(QColor("#a6a8ad"))
            painter.drawEllipse(QPointF(x, y), 9, 9)

    def _labels_and_overlays(self, painter: QPainter) -> None:
        view = self.viewport
        ink = self.palette().text().color()
        base = self.palette().base().color()
        along_scale, across_scale = view.scales
        text_px = self.ui_scale.text_pixels
        # A dense full-neck view can fit smaller labels than a zoomed-in fret range.
        string_gap = (
            abs(string_y(6, wire(self.minimum)) - string_y(5, wire(self.minimum))) * across_scale
        )
        lane_text = max(6, int(string_gap * 0.88))
        if self.show_frets:
            size = max(
                6,
                min(text_px(10), int(along_scale * (wire(self.maximum) - cell(self.maximum)[0]) * 1.3)),
            )
            for fret in range(self.minimum, self.maximum + 1):
                a, b = cell(fret)
                x = (a + b) / 2
                crowded = size if self.vertical else size * 1.6
                offset = size * (2.4 if along_scale * (b - a) < crowded and fret % 2 else 1.3)
                at = self._at(x, -edge(x) - offset / across_scale)
                width = size * (0.8 if fret < 10 else 1.3)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(base)
                painter.drawRoundedRect(
                    QRectF(at.x() - width / 2, at.y() - size * 0.6, width, size * 1.2), 2, 2
                )
                self._text(painter, at, str(fret), ink, size)
        if self.show_strings:
            size = min(text_px(9), lane_text)
            anchor = point(Position(6, 0))[0] if self.minimum == 0 else cell(self.minimum)[0] - 15
            x = anchor - max(25, size * 2.8) / along_scale
            for string in STRINGS:
                label = f"{string} {self.tuning.string_name(string, False)}"
                at = self._at(x, string_y(string, x))
                # Rotate the string labels with the board in portrait view to keep their lanes separate.
                painter.save()
                painter.translate(at)
                if self.vertical:
                    painter.rotate(-90)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(base)
                painter.drawRoundedRect(
                    QRectF(-size * 1.45, -size * 0.72, size * 2.9, size * 1.44), 4, 4
                )
                self._text(painter, QPointF(), label, ink, size, True)
                painter.restore()
        if self.show_notes:
            for string in STRINGS:
                for fret in range(self.minimum, self.maximum + 1):
                    pos = Position(string, fret)
                    if pos in self.markers:
                        continue
                    a, b = cell(fret)
                    label = self.tuning.name_of(self.tuning.pitch(pos), False)
                    size = max(
                        6,
                        min(
                            text_px(11),
                            lane_text,
                            int((b - a) * along_scale * (0.63 if len(label) == 1 else 0.43)),
                        ),
                    )
                    at = self._at(*point(pos))
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(QColor(22, 16, 22, 211))
                    painter.drawRoundedRect(
                        QRectF(at.x() - size, at.y() - size * 0.65, size * 2, size * 1.3), 3, 3
                    )
                    self._text(painter, at, label, QColor("#f0e2d5"), size, True)
        if self.hover is not None:
            at = self._at(*point(self.hover))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor("#ffffff"), 1.4))
            r = view.marker_radius(self.hover, self.ui_scale.pixels(15))
            painter.drawEllipse(at, r + 2, r + 2)
        if self.barre and self.minimum <= self.barre.fret <= self.maximum:
            b = self.barre
            p1, p2 = Position(b.low_string, b.fret), Position(b.high_string, b.fret)
            r = view.marker_radius(p1, self.ui_scale.pixels(15))
            painter.setPen(QPen(QColor(CYAN), 2 * r, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawLine(self._at(*point(p1, True)), self._at(*point(p2, True)))
        for pos, marker in self.markers.items():
            if self.minimum <= pos.fret <= self.maximum:
                self._marker(painter, pos, marker)
        for string in self.muted:
            if self.minimum == 0:
                self._marker(painter, Position(string, 0), MUTED_MARKER)
            else:
                x = cell(self.minimum)[0] - 15
                radius = min(
                    self.ui_scale.pixels(8),
                    view.marker_radius(Position(string, self.minimum)),
                )
                self._draw_marker(
                    painter,
                    self._at(x, string_y(string, x)),
                    radius,
                    MUTED_MARKER,
                )

    def _marker(self, painter: QPainter, pos: Position, marker: Marker) -> None:
        at = self._at(*point(pos, marker.finger))
        r = self.viewport.marker_radius(pos, self.ui_scale.pixels(15))
        self._draw_marker(painter, at, r, marker)
        if marker.note and self.show_marker_notes:
            x, y = point(pos, marker.finger)
            size = max(6, min(self.ui_scale.text_pixels(10), round(r * 1.55)))
            caption = self._at(x - (r + size * 0.9) / self.viewport.scales[0], y)
            self._text(painter, caption, marker.note, QColor("#fff2df"), size, True)

    def _draw_marker(self, painter: QPainter, at: QPointF, r: float, marker: Marker) -> None:
        painter.setPen(QPen(QColor("#211a21"), 1))
        painter.setBrush(QColor(marker.color))
        painter.drawEllipse(at, r, r)
        if marker.label:
            ratio = self.ui_scale.font / 100
            size = max(6, min(round(r * 1.6), round(r * 1.22 * ratio)))
            self._text(painter, at, marker.label, QColor("#211a21"), size, True)

    @staticmethod
    def _text(
        painter: QPainter, center: QPointF, text: str, color: QColor, size: int, bold: bool = False
    ) -> None:
        font = QFont(painter.font())
        font.setPixelSize(size)
        font.setBold(bold)
        painter.setFont(font)
        painter.setPen(color)
        metrics = QFontMetricsF(font, painter.device())
        width = metrics.horizontalAdvance(text) + 2
        height = metrics.height() + 2
        painter.drawText(
            QRectF(center.x() - width / 2, center.y() - height / 2, width, height),
            Qt.AlignmentFlag.AlignCenter,
            text,
        )


class FretboardView(QWidget):
    """Keep the marker legend at the bottom right, clear of the drawing."""

    def __init__(self, entries: Legend) -> None:
        super().__init__()
        self.board = Fretboard()
        self.legend = QLabel()
        self.legend.setObjectName("muted")
        self.legend.setAccessibleName("Fretboard marker legend")
        self.legend.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.legend.setTextFormat(Qt.TextFormat.RichText)
        self.legend.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addWidget(self.board)
        layout.addWidget(self.legend)
        self.set_legend(entries)

    def set_legend(self, entries: Legend) -> None:
        items = []
        for marker, description in entries:
            symbol = escape(marker.label) if marker.label else "•"
            caption = escape(description).replace(" ", "&nbsp;")
            items.append(
                f'<span style="color: #211a21; background-color: {marker.color}; font-weight: bold;">'
                f"&nbsp;{symbol}&nbsp;</span>&nbsp;{caption}"
            )
        self.legend.setText(" &nbsp; ".join(items))


class LandmarkImage(QWidget):
    changed = Signal()

    def __init__(self, path: str) -> None:
        super().__init__()
        self.image = QImage(path)
        self.points: list[tuple[float, float]] = []
        self.setMinimumSize(640, 280)

    def photo_rect(self) -> QRectF:
        if self.image.isNull():
            return QRectF()
        factor = min(self.width() / self.image.width(), self.height() / self.image.height())
        w, h = self.image.width() * factor, self.image.height() * factor
        return QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h)

    def paintEvent(self, event: object) -> None:
        painter = QPainter(self)
        rect = self.photo_rect()
        painter.drawImage(rect, self.image)
        painter.setPen(QPen(QColor("#ffab4b"), 2))
        for i, (x, y) in enumerate(self.points, 1):
            at = QPointF(rect.left() + x * rect.width(), rect.top() + y * rect.height())
            painter.drawEllipse(at, 5, 5)
            painter.drawText(at + QPointF(7, -7), str(i))

    def mousePressEvent(self, event: QMouseEvent) -> None:
        rect = self.photo_rect()
        pos = event.position()
        if len(self.points) < 4 and rect.contains(pos) and event.button() == Qt.MouseButton.LeftButton:
            self.points.append(
                ((pos.x() - rect.left()) / rect.width(), (pos.y() - rect.top()) / rect.height())
            )
            self.changed.emit()
            self.update()


def choose_photo(parent: QWidget) -> Photo | None:
    name, _ = QFileDialog.getOpenFileName(
        parent, "Choose a straight-on guitar photo", "", "Images (*.png *.jpg *.jpeg *.webp *.bmp)"
    )
    if not name:
        return None
    dialog = QDialog(parent)
    dialog.setWindowTitle("Calibrate the guitar photo")
    dialog.resize(870, 500)
    layout = QVBoxLayout(dialog)
    instructions = QLabel()
    instructions.setWordWrap(True)
    layout.addWidget(instructions)
    preview = LandmarkImage(name)
    layout.addWidget(preview, 1)
    buttons = QHBoxLayout()
    undo, cancel, save = QPushButton("Undo point"), QPushButton("Cancel"), QPushButton("Use photo")
    buttons.addWidget(undo)
    buttons.addStretch()
    buttons.addWidget(cancel)
    buttons.addWidget(save)
    layout.addLayout(buttons)
    targets = (
        "string 6 at the nut",
        "string 6 at the 24th fret wire",
        "string 1 at the 24th fret wire",
        "string 1 at the nut",
    )

    def refresh() -> None:
        i = len(preview.points)
        candidate = Photo(str(Path(name).resolve()), tuple(preview.points))
        valid = i == 4 and candidate.image_and_transform() is not None
        instructions.setText(
            "This image could not be opened."
            if preview.image.isNull()
            else f"Point {i + 1} of 4. Click {targets[i]}."
            if i < 4
            else "All four landmarks are set."
            if valid
            else "These points cannot calibrate the photo. Undo and place them again."
        )
        save.setEnabled(valid)
        undo.setEnabled(i > 0)

    def remove_point() -> None:
        preview.points.pop()
        preview.update()
        refresh()

    preview.changed.connect(refresh)
    undo.clicked.connect(remove_point)
    cancel.clicked.connect(dialog.reject)
    save.clicked.connect(dialog.accept)
    refresh()
    if dialog.exec() == QDialog.DialogCode.Accepted:
        return Photo(str(Path(name).resolve()), tuple(preview.points))
    return None
