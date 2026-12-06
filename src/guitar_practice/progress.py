"""Practice totals, trends, due reviews and an interactive position heatmap."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from math import ceil, log2
from statistics import median
from time import time
import sqlite3

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QGridLayout, QHeaderView, QTableWidget, QTableWidgetItem, QWidget

from .fretboard import Fretboard
from .music import Position, STRINGS, positions
from .scaling import UIScale
from .store import Store
from .widgets import BoardOptions, Page, Preferences, button, combo, label, panel, row

METRICS = (
    "Recall accuracy",
    "Median response time",
    "Attempts",
    "Estimated mastery",
    "Since last success",
)
SKILLS = ("Identification", "Location recall", "Intervals", "Execution", "Voicing")


def duration(seconds: float) -> str:
    if seconds < 60:
        return f"{round(seconds)} s"
    total_minutes = round(seconds / 60)
    hours, minutes = divmod(total_minutes, 60)
    return f"{hours} h {minutes:02} m" if hours else f"{minutes} min"


def accuracy(rows: list[sqlite3.Row]) -> float:
    return sum(row["correct"] for row in rows) / len(rows) if rows else 0


def heat_value(
    rows: list[sqlite3.Row],
    metric: str,
    now: float,
    max_attempts: int,
) -> tuple[float | None, str]:
    if not rows:
        return None, "Unpracticed"
    if metric == "Recall accuracy":
        rate = accuracy(rows)
        return rate, f"{rate:.0%} correct"
    if metric == "Median response time":
        seconds = median(row["response"] for row in rows)
        return 1 / (1 + seconds / 4), f"{seconds:.1f} s median"
    if metric == "Attempts":
        return log2(1 + len(rows)) / log2(1 + max_attempts), f"{len(rows)} attempts"
    if metric == "Estimated mastery":
        score = (sum(row["rating"] - 1 for row in rows) / 3 + 0.5) / (len(rows) + 1)
        return score, f"{score:.0%} estimated mastery"
    latest = next((r["ts"] for r in reversed(rows) if r["correct"]), None)
    if latest is None:
        return 0.0, "No successful recall yet"
    days = max(0, (now - latest) / 86400)
    return 1 / (
        1 + days / 7
    ), f"{duration((now - latest))} since success" if days < 1 else f"{days:.1f} days since success"


def heat_color(value: float | None) -> QColor:
    if value is None:
        return QColor(114, 110, 125, 150)
    low, high = (209, 98, 76), (68, 204, 179)
    rgb = [round(a + (b - a) * value) for a, b in zip(low, high, strict=True)]
    return QColor(*rgb, 223)


class Chart(QWidget):
    """Small bar chart with tooltips containing every unrounded value."""

    def __init__(self) -> None:
        super().__init__()
        self.values: list[tuple[str, float | None, str]] = []
        self.maximum = 0.0
        self.ui_scale = UIScale()
        self.setMinimumHeight(155)

    def set_ui_scale(self, scale: UIScale) -> None:
        self.ui_scale = scale
        self.setMinimumHeight(scale.pixels(155) + max(0, scale.text_pixels(17) - scale.pixels(17)))
        self.update()

    def series(self, values: list[tuple[str, float | None, str]], maximum: float = 0) -> None:
        self.values, self.maximum = values, maximum
        self.setToolTip("\n".join(f"{name} · {value}" for name, _, value in values))
        self.setAccessibleName(self.toolTip())
        self.update()

    def paintEvent(self, event: object) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.values:
            return
        text = self.palette().text().color()
        px = self.ui_scale.pixels
        font = QFont(self.font())
        font.setPointSizeF(8 * self.ui_scale.font_factor)
        painter.setFont(font)
        metrics = painter.fontMetrics()
        chart_top = px(18)
        chart_bottom = self.height() - metrics.height() - px(10)
        spacing = max(1.0, (self.width() - px(12)) / len(self.values))
        label_width = min(
            self.width(), max(metrics.horizontalAdvance(name) for name, _, _ in self.values) + px(4)
        )
        label_step = max(1, ceil(label_width / spacing), 2 if len(self.values) > 10 else 1)
        maximum = self.maximum or max((value or 0) for _, value, _ in self.values) or 1
        painter.setPen(self.palette().mid().color())
        for y in (chart_top, (chart_top + chart_bottom) // 2, chart_bottom):
            painter.drawLine(px(4), y, self.width() - px(4), y)
        for i, (name, value, _) in enumerate(self.values):
            x = px(6) + (i + 0.5) * spacing
            if value is not None:
                height = max(px(2), (chart_bottom - chart_top) * value / maximum)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(self.palette().highlight())
                w = min(px(36), spacing * 0.56)
                painter.drawRoundedRect(
                    QRectF(x - w / 2, chart_bottom - height, w, height), px(3), px(3)
                )
            if (len(self.values) - 1 - i) % label_step == 0:
                left = min(self.width() - label_width, max(0, x - label_width / 2))
                painter.setPen(text)
                painter.drawText(
                    QRectF(left, chart_bottom + px(5), label_width, metrics.height()),
                    Qt.AlignmentFlag.AlignCenter,
                    name,
                )


class Overview(Page):
    def __init__(self, store: Store, practice_notes, practice_chords) -> None:
        super().__init__()
        self.store = store
        self.settings = Preferences()
        grid = QGridLayout()
        grid.setSpacing(11)
        self.metrics = {}
        for i, name in enumerate(
            ("Practice time", "Exercises rated", "Recall accuracy", "Median response")
        ):
            card, contents = panel()
            contents.addWidget(label(name, "muted"))
            self.metrics[name] = label("—", "metric")
            contents.addWidget(self.metrics[name])
            grid.addWidget(card, 0, i)
        self.content.addLayout(grid)
        actions = row()
        for name, action, main in (
            ("Practice notes", practice_notes, True),
            ("Practice chords", practice_chords, False),
        ):
            control = button(name, main)
            control.clicked.connect(action)
            actions.addWidget(control)
        actions.addStretch()
        self.content.addLayout(actions)
        review, layout = panel()
        self.due_title = label("Due for review", "section")
        self.due = label(wrap=True)
        layout.addWidget(self.due_title)
        layout.addWidget(self.due)
        self.content.addWidget(review)
        trends, chart_layout = panel()
        self.chart_choice = combo(("Last 14 days", "Last 8 weeks"))
        chart_title = row(label("Practice time", "section"))
        chart_title.addStretch()
        chart_title.addWidget(self.chart_choice)
        chart_layout.addLayout(chart_title)
        self.chart = Chart()
        chart_layout.addWidget(self.chart)
        self.content.addWidget(trends)
        self.chart_choice.currentIndexChanged.connect(self.refresh)
        self.content.addStretch()

    def preferences(self, settings: Preferences) -> None:
        self.settings = settings
        self.refresh()

    def refresh(self) -> None:
        rows, totals = self.store.attempts(), self.store.daily_time()
        recall = [r for r in rows if r["skill"] != "Transition"]
        response = [r["response"] for r in recall]
        values = (
            duration(sum(totals.values())),
            str(len(rows)),
            f"{accuracy(recall):.0%}" if recall else "—",
            f"{median(response):.1f} s" if response else "—",
        )
        for control, value in zip(self.metrics.values(), values, strict=True):
            control.setText(value)
        due = self.store.due(self.settings.tuning.key)
        counts = defaultdict(int)
        for item in due:
            counts[item["skill"]] += 1
        self.due_title.setText(f"Due for review · {len(due)}")
        items = [f"{kind} {count}" for kind, count in sorted(counts.items())]
        examples = list(dict.fromkeys(r["label"] for r in due))[:3]
        self.due.setText(
            "   ·   ".join(items) + "\n" + "\n".join(examples)
            if due
            else "No cards are due in this tuning. Start a round to learn new material."
        )
        today = date.today()
        bars = []
        if self.chart_choice.currentIndex() == 0:
            for i in range(13, -1, -1):
                day = today - timedelta(days=i)
                seconds = totals.get(day.isoformat(), 0)
                bars.append((day.strftime("%d %b"), seconds or None, duration(seconds)))
        else:
            monday = today - timedelta(days=today.weekday())
            for i in range(7, -1, -1):
                day = monday - timedelta(weeks=i)
                seconds = sum(totals.get((day + timedelta(days=j)).isoformat(), 0) for j in range(7))
                bars.append((day.strftime("%d %b"), seconds or None, duration(seconds)))
        self.chart.series(bars)


class Statistics(Page):
    def __init__(self, store: Store) -> None:
        super().__init__()
        self.settings = Preferences()
        self.store = store
        self.history: dict[Position, list[sqlite3.Row]] = {}
        self.selected = Position(6, 0)
        self.heat_metric = combo(METRICS)
        self.heat_metric.setAccessibleName("Heatmap metric")
        self.skill = combo(SKILLS)
        self.skill.setAccessibleName("Heatmap skill")
        heading = row(label("Fretboard heatmap", "section"), self.heat_metric, self.skill)
        heading.addStretch()
        self.content.addLayout(heading)
        self.board = Fretboard()
        self.board.heat_mode = True
        self.options = BoardOptions(self.board, note_layers=False)
        self.content.addWidget(self.options)
        self.content.addWidget(self.board)
        self.legend = label(style="muted")
        self.content.addWidget(self.legend)
        self.inspect_text = label(style="section", wrap=True)
        self.content.addWidget(self.inspect_text)
        summary, summary_layout = panel()
        self.content.addWidget(summary)
        self.strong = label(wrap=True)
        self.weak = label(wrap=True)
        summary_layout.addWidget(self.strong)
        summary_layout.addWidget(self.weak)
        trend, trend_layout = panel()
        trend_layout.addWidget(label("Recall accuracy over time", "section"))
        self.chart = Chart()
        trend_layout.addWidget(self.chart)
        self.content.addWidget(trend)
        scores, scores_layout = panel()
        scores_layout.addWidget(label("Chord mastery and transitions", "section"))
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(("Type", "Exercise", "Attempts", "Accuracy", "Avg rating"))
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().hide()
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setMinimumHeight(215)
        scores_layout.addWidget(self.table)
        self.content.addWidget(scores)
        self.content.addStretch()
        self.heat_metric.currentIndexChanged.connect(self.refresh_heat)
        self.skill.currentIndexChanged.connect(self.refresh_heat)
        self.board.clicked.connect(self.inspect)

    def preferences(self, settings: Preferences) -> None:
        self.settings = settings
        settings.apply_to(self.board, photo=False)
        self.options.sync()
        self.refresh()

    def set_ui_scale(self, scale: UIScale) -> None:
        super().set_ui_scale(scale)
        self.table.setMinimumHeight(scale.pixels(215))
        self.table.verticalHeader().setDefaultSectionSize(
            max(scale.pixels(30), self.table.fontMetrics().height() + scale.pixels(6))
        )
        self.table.horizontalHeader().setDefaultSectionSize(scale.pixels(100))

    def refresh(self) -> None:
        self.refresh_heat()
        tuning = self.settings.tuning.key
        by_day = defaultdict(list)
        for r in self.store.attempts(tuning):
            if r["skill"] != "Transition":
                by_day[r["day"]].append(r)
        today = date.today()
        bars = []
        for i in range(13, -1, -1):
            day = today - timedelta(days=i)
            rows = by_day[day.isoformat()]
            rate = accuracy(rows) if rows else None
            bars.append(
                (
                    day.strftime("%d %b"),
                    rate,
                    "No attempts" if rate is None else f"{rate:.0%} ({len(rows)} attempts)",
                )
            )
        self.chart.series(bars, 1)
        rows = self.store.proficiency(tuning)
        self.table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            fields = (
                r["skill"],
                r["label"],
                str(r["attempts"]),
                f"{r['accuracy']:.0%}",
                f"{r['rating']:.1f}/4",
            )
            for j, field in enumerate(fields):
                self.table.setItem(i, j, QTableWidgetItem(field))

    def refresh_heat(self) -> None:
        self.history = self.store.position_history(self.settings.tuning.key, self.skill.currentText())
        max_attempts = max((len(rows) for rows in self.history.values()), default=1)
        now = time()
        metric = self.heat_metric.currentText()
        self.board.heat = {
            p: heat_color(heat_value(self.history.get(p, []), metric, now, max_attempts)[0])
            for p in positions()
        }
        self.board.update()
        axes = {
            "Recall accuracy": "Low accuracy → High accuracy",
            "Median response time": "Slower → Faster",
            "Attempts": "Fewer → More",
            "Estimated mastery": "Lower mastery → Higher mastery",
            "Since last success": "Older / no success → Recent",
        }
        self.legend.setText(f"Gray · Unpracticed      |      Red to teal · {axes[metric]}")
        tuning = self.settings.tuning
        strings = {
            f"{s} ({tuning.string_name(s, False)})": [
                row for p, rows in self.history.items() if p.string == s for row in rows
            ]
            for s in STRINGS
        }
        regions = {
            f"frets {a}–{b}": [
                row for p, rows in self.history.items() if a <= p.fret <= b for row in rows
            ]
            for a, b in ((0, 5), (6, 12), (13, 17), (18, 24))
        }
        string_order = sorted((accuracy(rows), name) for name, rows in strings.items() if rows)
        region_order = sorted((accuracy(rows), name) for name, rows in regions.items() if rows)

        def describe(entries: list[tuple[float, str]], i: int) -> str:
            return f"{entries[i][1]} ({entries[i][0]:.0%})" if entries else "—"

        self.strong.setText(
            f"Strongest · String {describe(string_order, -1)}  |  {describe(region_order, -1)}"
        )
        self.weak.setText(
            f"Weakest · String {describe(string_order, 0)}  |  {describe(region_order, 0)}"
        )
        self.inspect(self.selected)

    def inspect(self, pos: Position) -> None:
        self.selected = pos
        rows = self.history.get(pos, [])
        tuning = self.settings.tuning
        _, value = heat_value(rows, self.heat_metric.currentText(), time(), max(1, len(rows)))
        self.inspect_text.setText(
            f"String {pos.string} · Fret {pos.fret} · {tuning.name_of(tuning.pitch(pos))} · {value}"
        )
