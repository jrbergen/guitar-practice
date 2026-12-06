"""Application entry point and main Qt window."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys

from PySide6.QtCore import QStandardPaths, QTimer, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QMainWindow,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .fretboard import Photo, choose_photo
from .music import STANDARD, TUNINGS, Tuning
from .practice import ChordPractice, NotePractice
from .progress import Overview, Statistics
from .reference import ChordLibrary, Explorer
from .store import Store
from .transitions import Transitions
from .widgets import Page, Preferences, apply_theme, button, combo, label, panel, row


def load_preferences(store: Store) -> Preferences:
    name = store.get("tuning", STANDARD.name)
    custom = store.get("custom_tuning", list(STANDARD.pitches))
    tuning = Tuning("Custom", tuple(custom)) if name == "Custom" else TUNINGS.get(name, STANDARD)
    data = store.get("photo")
    photo = (
        Photo(data["path"], tuple(tuple(p) for p in data["landmarks"]))
        if isinstance(data, dict)
        else None
    )
    return Preferences(
        tuning,
        float(store.get("reference", 440)),
        str(store.get("theme", "Dark")),
        bool(store.get("vertical", False)),
        bool(store.get("player", True)),
        photo,
    )


class Settings(Page):
    def __init__(self, value: Preferences, store: Store, save) -> None:
        super().__init__()
        self.save = save
        self.photo = value.photo
        self.tuning = combo((*TUNINGS, "Custom"), value.tuning.name)
        self.custom = QLineEdit()
        self.custom.setPlaceholderText("E2 A2 D3 G3 B3 E4")
        custom = Tuning("Custom", tuple(store.get("custom_tuning", list(STANDARD.pitches))))
        self.custom.setText(" ".join(custom.string_name(s) for s in (6, 5, 4, 3, 2, 1)))
        self.reference = QDoubleSpinBox()
        self.reference.setRange(300, 600)
        self.reference.setDecimals(2)
        self.reference.setSingleStep(0.5)
        self.reference.setValue(value.reference)
        self.reference.setSuffix(" Hz")
        self.theme = combo(("Dark", "Light"), value.theme)
        self.orientation = combo(
            ("Horizontal", "Vertical"), "Vertical" if value.vertical else "Horizontal"
        )
        self.perspective = combo(
            ("Player view", "Front view"), "Player view" if value.player else "Front view"
        )
        music, layout = panel()
        self.content.addWidget(music)
        layout.addWidget(label("Instrument", "section"))
        form = QFormLayout()
        form.addRow("Tuning", self.tuning)
        form.addRow("Open strings, 6 to 1", self.custom)
        form.addRow("A4 reference", self.reference)
        layout.addLayout(form)

        appearance, layout = panel()
        self.content.addWidget(appearance)
        layout.addWidget(label("Appearance", "section"))
        form = QFormLayout()
        form.addRow("Theme", self.theme)
        form.addRow("Default orientation", self.orientation)
        form.addRow("Default perspective", self.perspective)
        layout.addLayout(form)
        self.photo_label = label(wrap=True)
        layout.addWidget(self.photo_label)
        upload, clear = button("Calibrate a local photo"), button("Use vector guitar")
        upload.clicked.connect(self.pick_photo)
        clear.clicked.connect(self.clear_photo)
        photo_actions = row(upload, clear)
        photo_actions.addStretch()
        layout.addLayout(photo_actions)

        save_button = button("Apply settings", True)
        save_button.clicked.connect(self.apply)
        actions = row(save_button)
        actions.addStretch()
        self.content.addLayout(actions)
        self.status = label(style="status", wrap=True)
        self.content.addWidget(self.status)
        self.content.addStretch()
        self.tuning.currentTextChanged.connect(self.update_controls)
        self.update_controls()

    def update_controls(self) -> None:
        active = self.tuning.currentText() == "Custom"
        self.custom.setEnabled(active)
        self.photo_label.setText(
            f"Fretboard photo · {Path(self.photo.path).name}"
            if self.photo
            else "Fretboard display · GRG170DX-BKN vector guitar"
        )

    def pick_photo(self) -> None:
        photo = choose_photo(self)
        if photo is not None:
            self.photo = photo
            self.update_controls()
            self.status.setText("Photo calibrated. Apply settings to use it.")

    def clear_photo(self) -> None:
        self.photo = None
        self.update_controls()
        self.status.setText("Apply settings to use the vector guitar.")

    def apply(self) -> None:
        name = self.tuning.currentText()
        try:
            tuning = Tuning.custom(self.custom.text()) if name == "Custom" else TUNINGS[name]
        except ValueError as error:
            self.status.setText(str(error))
            return
        self.save(
            Preferences(
                tuning,
                self.reference.value(),
                self.theme.currentText(),
                self.orientation.currentIndex() == 1,
                self.perspective.currentIndex() == 0,
                self.photo,
            )
        )
        self.status.setText("Settings saved.")


PAGES = (
    ("Dashboard", "Practice time, recent activity and reviews."),
    ("Note practice", "Learn notes, octaves and intervals across the neck."),
    ("Chord practice", "Recall a chord, then check your grip and strumming strings."),
    ("Chord transitions", "Change shapes in time and rate each transition."),
    ("Fretboard explorer", "Inspect positions and see how musical patterns repeat."),
    ("Chord library", "Find a chord and compare validated voicings."),
    ("Statistics", "See which positions and shapes need more work."),
    ("Settings", "Tune the instrument and set up your view."),
)


class MainWindow(QMainWindow):
    def __init__(self, store: Store) -> None:
        super().__init__()
        self.store = store
        self.settings = load_preferences(store)
        apply_theme(QApplication.instance(), self.settings.theme)
        self.setWindowTitle("Guitar Practice")
        self.resize(1240, 850)
        self.setMinimumSize(780, 560)
        container = QWidget()
        shell = QHBoxLayout(container)
        shell.setContentsMargins(15, 15, 13, 14)
        shell.setSpacing(18)
        self.sidebar, left = panel()
        self.sidebar.setObjectName("sidebar")
        self.sidebar.setFixedWidth(192)
        left.setContentsMargins(11, 12, 11, 12)
        left.setSpacing(5)
        left.addWidget(label("Guitar Practice", "brand"))
        left.addWidget(label("Ibanez GRG170DX-BKN", "muted"))
        left.addSpacing(15)
        self.nav = QButtonGroup(self)
        self.nav.setExclusive(True)
        for i, (name, _) in enumerate(PAGES):
            item = button(name)
            item.setObjectName("nav")
            item.setCheckable(True)
            item.setToolTip(f"Ctrl+{i + 1}")
            self.nav.addButton(item, i)
            left.addWidget(item)
            binding = QShortcut(QKeySequence(f"Ctrl+{i + 1}"), self)
            binding.activated.connect(lambda index=i: self.show_page(index))
        left.addStretch()
        self.tuning_badge = label(style="status", wrap=True)
        self.tuning_notes = label(style="muted", wrap=True)
        left.addWidget(self.tuning_badge)
        left.addWidget(self.tuning_notes)
        shell.addWidget(self.sidebar)
        right = QVBoxLayout()
        right.setSpacing(13)
        header = QVBoxLayout()
        header.setSpacing(3)
        self.heading = label(style="title")
        self.intro = label(style="muted", wrap=True)
        header.addWidget(self.heading)
        header.addWidget(self.intro)
        head_row = row()
        head_row.addLayout(header, 1)
        self.full_button = button("Full screen")
        self.full_button.setToolTip("F11")
        self.full_button.clicked.connect(self.toggle_fullscreen)
        head_row.addWidget(self.full_button, 0, Qt.AlignmentFlag.AlignTop)
        right.addLayout(head_row)
        self.stack = QStackedWidget()
        self.pages: tuple[Page, ...] = (
            Overview(store, lambda: self.show_page(1), lambda: self.show_page(2)),
            NotePractice(store),
            ChordPractice(store),
            Transitions(store),
            Explorer(),
            ChordLibrary(),
            Statistics(store),
            Settings(self.settings, store, self.save_preferences),
        )
        for page in self.pages:
            self.stack.addWidget(page)
        right.addWidget(self.stack, 1)
        shell.addLayout(right, 1)
        self.setCentralWidget(container)
        self.nav.idClicked.connect(self.show_page)
        fullscreen = QShortcut(QKeySequence("F11"), self)
        fullscreen.activated.connect(self.toggle_fullscreen)
        self.apply_preferences()
        self.show_page(0)

    def toggle_fullscreen(self) -> None:
        if self.isFullScreen():
            self.showNormal()
            self.sidebar.show()
            self.full_button.setText("Full screen")
        else:
            self.showFullScreen()
            self.sidebar.hide()
            self.full_button.setText("Exit full screen")

    def show_page(self, index: int) -> None:
        self.nav.button(index).setChecked(True)
        self.heading.setText(PAGES[index][0])
        self.intro.setText(PAGES[index][1])
        self.stack.setCurrentIndex(index)
        self.pages[index].refresh()

    def save_preferences(self, value: Preferences) -> None:
        saved = {
            "tuning": value.tuning.name,
            "reference": value.reference,
            "theme": value.theme,
            "vertical": value.vertical,
            "player": value.player,
            "photo": None
            if value.photo is None
            else {"path": value.photo.path, "landmarks": value.photo.landmarks},
        }
        if value.tuning.name == "Custom":
            saved["custom_tuning"] = value.tuning.pitches
        self.store.settings(saved)
        self.settings = value
        self.apply_preferences()

    def apply_preferences(self) -> None:
        apply_theme(QApplication.instance(), self.settings.theme)
        tuning = self.settings.tuning
        self.tuning_badge.setText(tuning.name)
        self.tuning_notes.setText("  ".join(tuning.string_name(s, False) for s in (6, 5, 4, 3, 2, 1)))
        for page in self.pages:
            page.preferences(self.settings)

    def closeEvent(self, event: object) -> None:
        for page in self.pages[1:3]:
            if page.cards:
                page.finish()
        self.pages[3].finish()
        super().closeEvent(event)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Offline electric guitar practice")
    parser.add_argument(
        "--smoke-test", action="store_true", help="Open each page, then exit using an in-memory profile"
    )
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    app = QApplication([sys.argv[0]])
    app.setApplicationName("Guitar Practice")
    app.setOrganizationName("Guitar Practice")
    location = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
    path = (
        ":memory:"
        if args.smoke_test
        else os.getenv("GUITAR_PRACTICE_DB", str(Path(location) / "practice.sqlite3"))
    )
    store = Store(path)
    window = MainWindow(store)
    window.show()
    if args.smoke_test:

        def finish_smoke_test() -> None:
            for index in range(len(PAGES)):
                window.show_page(index)
                app.processEvents()
            print(f"Opened all {len(PAGES)} pages on Qt platform {app.platformName()}.")
            window.close()

        QTimer.singleShot(100, finish_smoke_test)
    try:
        return app.exec()
    finally:
        store.close()


if __name__ == "__main__":
    raise SystemExit(main())
