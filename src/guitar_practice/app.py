"""Application entry point and main Qt window."""

from __future__ import annotations

import argparse
from dataclasses import replace
import os
from pathlib import Path
import sys

from PySide6.QtCore import QStandardPaths, QTimer, Qt
from PySide6.QtGui import QFontMetrics, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QMainWindow,
    QScrollArea,
    QSlider,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .fretboard import Fretboard, Photo, choose_photo
from .metronome import MetronomePage
from .music import STANDARD, TUNINGS, Tuning
from .practice import ChordPractice, NotePractice
from .profiles import ProfilePicker, ProfileSettings, StartupProfileDialog
from .progress import Chart, Overview, Statistics
from .reference import ChordLibrary, Explorer
from .scales import ScaleExplorer, ScalePractice
from .scaling import DEFAULT_SCALE, FONT_SCALE_RANGE, UI_SCALE_RANGE, UIScale
from .store import Store
from .transitions import Transitions
from .widgets import ChordDetails, Page, Preferences, apply_theme, button, combo, label, panel, row


def load_scale(store: Store, name: str, bounds: tuple[int, int]) -> int:
    value = store.get(name, DEFAULT_SCALE)
    if type(value) is int and bounds[0] <= value <= bounds[1]:
        return value
    return DEFAULT_SCALE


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
        UIScale(
            load_scale(store, "ui_scale", UI_SCALE_RANGE),
            load_scale(store, "font_scale", FONT_SCALE_RANGE),
        ),
    )


class Settings(Page):
    def __init__(
        self, value: Preferences, store: Store, save, save_scale, select_user, reset_statistics
    ) -> None:
        super().__init__()
        self.save = save
        self.save_scale = save_scale
        self.photo = value.photo
        display, layout = panel()
        self.content.addWidget(display)
        layout.addWidget(label("Display", "section"))
        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.ui_scale = self.add_scale_slider(
            form, "Master UI scale", UI_SCALE_RANGE, value.scale.master
        )
        self.font_scale = self.add_scale_slider(
            form, "UI font scale", FONT_SCALE_RANGE, value.scale.font
        )
        layout.addLayout(form)
        reset = button("Reset scales")
        reset.clicked.connect(self.reset_scales)
        self.apply_scales_button = button("Apply scales", True)
        self.apply_scales_button.clicked.connect(self.apply_scales)
        scale_actions = row(self.apply_scales_button, reset)
        scale_actions.addStretch()
        layout.addLayout(scale_actions)
        layout.addWidget(label("Font scaling multiplies the master scale.", "muted", wrap=True))

        self.users = ProfileSettings(store, select_user, reset_statistics)
        self.content.addWidget(self.users)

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
        self.reference.setToolTip(
            "The pitch of concert A4. Changing the guitar's tuning changes the open strings."
        )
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
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        form.addRow("Tuning", self.tuning)
        form.addRow("Open strings, 6 to 1", self.custom)
        form.addRow("A4 reference", self.reference)
        layout.addLayout(form)

        appearance, layout = panel()
        self.content.addWidget(appearance)
        layout.addWidget(label("Appearance", "section"))
        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        form.addRow("Theme", self.theme)
        form.addRow("Default orientation", self.orientation)
        form.addRow("Default perspective", self.perspective)
        layout.addLayout(form)
        self.photo_label = label(wrap=True)
        layout.addWidget(self.photo_label)
        upload, clear = button("Calibrate photo"), button("Use vector guitar")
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

    @staticmethod
    def add_scale_slider(form: QFormLayout, name: str, bounds: tuple[int, int], value: int) -> QSlider:
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setAccessibleName(name)
        slider.setRange(*bounds)
        slider.setSingleStep(5)
        slider.setPageStep(10)
        slider.setValue(value)
        percentage = label(f"{value}%")
        slider.valueChanged.connect(lambda amount: percentage.setText(f"{amount}%"))
        caption = label(name)
        caption.setBuddy(slider)
        controls = row()
        controls.addWidget(slider, 1)
        controls.addWidget(percentage)
        form.addRow(caption, controls)
        return slider

    def reset_scales(self) -> None:
        self.ui_scale.setValue(DEFAULT_SCALE)
        self.font_scale.setValue(DEFAULT_SCALE)

    def selected_scale(self) -> UIScale:
        return UIScale(self.ui_scale.value(), self.font_scale.value())

    def apply_scales(self) -> None:
        self.save_scale(self.selected_scale())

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
                self.selected_scale(),
            )
        )
        self.status.setText("Settings saved.")


PAGES = (
    ("Dashboard", "Practice time, recent activity and reviews."),
    ("Note practice", "Learn notes, octaves and intervals across the neck."),
    ("Chord practice", "Learn with visible fingerings or practice recalling chord shapes."),
    ("Chord transitions", "Change shapes in time and rate each transition."),
    ("Fretboard explorer", "Inspect positions and see how musical patterns repeat."),
    ("Chord library", "Find a chord and compare validated voicings."),
    ("Statistics", "See which positions and shapes need more work."),
    ("Settings", "Tune the instrument and set up your view."),
    ("Scale practice", "Recall scales from different starting frets and check the diagrams."),
    ("Scale explorer", "See the full pattern as you change the scale or click a starting fret."),
    ("Metronome", ""),
)
# Keep page IDs and their keyboard shortcuts stable while grouping related pages in the menus.
NAVIGATION_ORDER = (0, 1, 2, 3, 8, 10, 4, 9, 5, 6, 7)
PAGE_SHORTCUTS = (
    "Ctrl+1", "Ctrl+2", "Ctrl+3", "Ctrl+4", "Ctrl+5", "Ctrl+6",
    "Ctrl+7", "Ctrl+8", "Ctrl+9", "Ctrl+0", "Ctrl+M",
)


class MainWindow(QMainWindow):
    def __init__(self, store: Store) -> None:
        super().__init__()
        self.store = store
        self.settings = load_preferences(store)
        self._maximized_before_fullscreen = False
        application = QApplication.instance()
        application.setStyle("Fusion")
        apply_theme(application, self.settings.theme, self.settings.scale)
        self.setWindowTitle("Guitar Practice")
        self.resize(1240, 850)
        self.setMinimumSize(780, 560)
        container = QWidget()
        self.shell = QHBoxLayout(container)
        self.sidebar, left = panel()
        self.sidebar.setObjectName("sidebar")
        left.setContentsMargins(1, 1, 1, 1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.viewport().setAutoFillBackground(False)
        nav_body = QWidget()
        scroll.setWidget(nav_body)
        left.addWidget(scroll)
        self.nav_layout = QVBoxLayout(nav_body)
        self.brand = label("Guitar Practice", "brand", wrap=True)
        self.nav_layout.addWidget(self.brand)
        self.nav_layout.addWidget(label("Ibanez GRG170DX-BKN", "muted", wrap=True))
        self.nav = QButtonGroup(self)
        self.nav.setExclusive(True)
        for i in NAVIGATION_ORDER:
            name, _ = PAGES[i]
            key = PAGE_SHORTCUTS[i]
            item = button(name)
            item.setObjectName("nav")
            item.setCheckable(True)
            item.setToolTip(key)
            self.nav.addButton(item, i)
            self.nav_layout.addWidget(item)
            binding = QShortcut(QKeySequence(key), self)
            binding.activated.connect(lambda index=i: self.show_page(index))
        self.nav_layout.addStretch()
        self.tuning_badge = label(style="status", wrap=True)
        self.tuning_notes = label(style="muted", wrap=True)
        self.nav_layout.addWidget(self.tuning_badge)
        self.nav_layout.addWidget(self.tuning_notes)
        self.shell.addWidget(self.sidebar)
        self.page_layout = QVBoxLayout()
        self.header = QWidget()
        header = QVBoxLayout(self.header)
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(3)
        self.heading = label(style="title", wrap=True)
        self.intro = label(style="muted", wrap=True)
        header.addWidget(self.heading)
        header.addWidget(self.intro)
        head_row = row()
        head_row.addWidget(self.header, 1)
        self.page_picker = combo(())
        for i in NAVIGATION_ORDER:
            self.page_picker.addItem(PAGES[i][0], i)
        self.page_picker.setAccessibleName("Page")
        self.page_picker.activated.connect(lambda: self.show_page(self.page_picker.currentData()))
        head_row.addWidget(self.page_picker, 1)
        self.user_picker = ProfilePicker("Active practice user")
        head_row.addWidget(self.user_picker, 0, Qt.AlignmentFlag.AlignTop)
        self.full_button = button("Full screen")
        self.full_button.setToolTip("F11")
        self.full_button.clicked.connect(self.toggle_fullscreen)
        head_row.addWidget(self.full_button, 0, Qt.AlignmentFlag.AlignTop)
        self.page_layout.addLayout(head_row)
        self.stack = QStackedWidget()
        notes, chords, scales = NotePractice(store), ChordPractice(store), ScalePractice(store)
        self.flashcards = (notes, chords, scales)
        self.transitions = Transitions(store)
        self.pages: tuple[Page, ...] = (
            Overview(store, lambda: self.show_page(1), lambda: self.show_page(2)),
            notes,
            chords,
            self.transitions,
            Explorer(),
            ChordLibrary(),
            Statistics(store),
            Settings(
                self.settings,
                store,
                self.save_preferences,
                self.save_scale,
                self.select_user,
                self.reset_user_statistics,
            ),
            scales,
            ScaleExplorer(),
            MetronomePage(),
        )
        for page in self.pages:
            self.stack.addWidget(page)
        self.page_layout.addWidget(self.stack, 1)
        self.shell.addLayout(self.page_layout, 1)
        self.setCentralWidget(container)
        self.nav.idClicked.connect(self.show_page)
        fullscreen = QShortcut(QKeySequence("F11"), self)
        fullscreen.activated.connect(self.toggle_fullscreen)
        self.user_picker.activated.connect(lambda: self.select_user(self.user_picker.currentData()))
        self.refresh_user_pickers()
        self.apply_preferences()
        self.show_page(0)

    def toggle_fullscreen(self) -> None:
        if not self.isFullScreen():
            self._maximized_before_fullscreen = self.isMaximized()
            self.showFullScreen()
        elif self._maximized_before_fullscreen:
            self.showMaximized()
        else:
            self.showNormal()
        self.full_button.setText("Exit full screen" if self.isFullScreen() else "Full screen")
        self.update_navigation()

    def show_page(self, index: int) -> None:
        self.nav.button(index).setChecked(True)
        self.page_picker.setCurrentIndex(self.page_picker.findData(index))
        self.heading.setText(PAGES[index][0])
        self.intro.setText(PAGES[index][1])
        self.intro.setVisible(bool(self.intro.text()))
        self.stack.setCurrentIndex(index)
        self.pages[index].refresh()

    def refresh_user_pickers(self) -> None:
        profiles, active = self.store.profiles(), self.store.active_profile
        self.user_picker.populate(profiles, active)
        self.pages[7].users.update_profiles(profiles, active)

    def confirm_startup_user(self) -> bool:
        profiles = self.store.profiles()
        if len(profiles) > 1:
            dialog = StartupProfileDialog(profiles, self.store.active_profile, self)
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return False
            self.select_user(dialog.picker.currentData())
        return True

    def select_user(self, profile_id: int) -> None:
        if profile_id != self.store.active_profile.id:
            self.finish_practice()
            self.store.select_profile(profile_id)
            for page in (*self.flashcards, self.transitions):
                page.status.clear()
        self.refresh_user_pickers()
        self.stack.currentWidget().refresh()

    def reset_user_statistics(self, profile_id: int, today_only: bool) -> None:
        if profile_id == self.store.active_profile.id:
            self.finish_practice()
        self.store.reset_statistics(profile_id, today_only=today_only)
        self.stack.currentWidget().refresh()

    def save_preferences(self, value: Preferences) -> None:
        saved = {
            "tuning": value.tuning.name,
            "reference": value.reference,
            "theme": value.theme,
            "vertical": value.vertical,
            "player": value.player,
            "ui_scale": value.scale.master,
            "font_scale": value.scale.font,
            "photo": None
            if value.photo is None
            else {"path": value.photo.path, "landmarks": value.photo.landmarks},
        }
        if value.tuning.name == "Custom":
            saved["custom_tuning"] = value.tuning.pitches
        self.store.settings(saved)
        self.settings = value
        self.apply_preferences()

    def save_scale(self, scale: UIScale) -> None:
        self.store.settings({"ui_scale": scale.master, "font_scale": scale.font})
        self.settings = replace(self.settings, scale=scale)
        self.apply_appearance()

    def apply_preferences(self) -> None:
        self.apply_appearance()
        tuning = self.settings.tuning
        self.tuning_badge.setText(tuning.name)
        self.tuning_notes.setText("  ".join(tuning.string_name(s, False) for s in (6, 5, 4, 3, 2, 1)))
        for page in self.pages:
            page.preferences(self.settings)

    def apply_appearance(self) -> None:
        scale = self.settings.scale
        apply_theme(QApplication.instance(), self.settings.theme, scale)
        px = scale.pixels
        self.shell.setContentsMargins(px(15), px(15), px(13), px(14))
        self.shell.setSpacing(px(18))
        self.nav_layout.setContentsMargins(px(10), px(11), px(10), px(11))
        self.nav_layout.setSpacing(px(5))
        self.page_layout.setSpacing(px(13))
        nav_font = QFontMetrics(self.nav.button(0).font())
        widest = max(nav_font.horizontalAdvance(title) for title, _ in PAGES)
        self.sidebar.setFixedWidth(max(px(192), widest + px(66)))
        self.update_navigation()
        for widget_type in (Fretboard, ChordDetails, Chart):
            for widget in self.findChildren(widget_type):
                widget.set_ui_scale(scale)
        for page in self.pages:
            page.set_ui_scale(scale)

    def update_navigation(self) -> None:
        scale = self.settings.scale
        fullscreen = self.isFullScreen()
        room = max(scale.pixels(540), scale.text_pixels(540))
        if not fullscreen:
            room += self.sidebar.width()
        compact = self.width() < room
        self.sidebar.setVisible(not fullscreen and not compact)
        self.page_picker.setVisible(compact)
        self.header.setVisible(not compact)

    def resizeEvent(self, event: object) -> None:
        super().resizeEvent(event)
        if self.centralWidget() is not None:
            self.update_navigation()

    def finish_practice(self) -> None:
        for page in self.flashcards:
            if page.cards:
                page.finish()
        self.transitions.finish()

    def closeEvent(self, event: object) -> None:
        self.finish_practice()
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
    app.setDesktopFileName("guitar-practice")
    app.setWindowIcon(QIcon(str(Path(__file__).with_name("icons") / "guitar-practice.svg")))
    location = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
    path = (
        ":memory:"
        if args.smoke_test
        else os.getenv("GUITAR_PRACTICE_DB", str(Path(location) / "practice.sqlite3"))
    )
    store = Store(path)
    try:
        window = MainWindow(store)
        window.show()
        if not window.confirm_startup_user():
            return 0
        if args.smoke_test:

            def finish_smoke_test() -> None:
                for index in range(len(PAGES)):
                    window.show_page(index)
                    app.processEvents()
                print(f"Opened all {len(PAGES)} pages on Qt platform {app.platformName()}.")
                window.close()

            QTimer.singleShot(100, finish_smoke_test)
        return app.exec()
    finally:
        store.close()


if __name__ == "__main__":
    raise SystemExit(main())
