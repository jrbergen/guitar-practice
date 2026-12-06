import os
from time import monotonic

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from guitar_practice.app import MainWindow, load_preferences
from guitar_practice.chords import Chord, grouped_chords
from guitar_practice.exercises import Card, Kind
from guitar_practice.fretboard import Photo, chord_markers
from guitar_practice.geometry import point, string_y, wire
from guitar_practice.learning import Rating
from guitar_practice.music import STANDARD, Position
from guitar_practice.scaling import UIScale
from guitar_practice.store import Store
from guitar_practice.transitions import resolve


@pytest.fixture(scope="module")
def application():
    return QApplication.instance() or QApplication([])


@pytest.fixture()
def window(application):
    store = Store(":memory:")
    widget = MainWindow(store)
    widget.show()
    application.processEvents()
    yield widget, store
    widget.close()
    application.processEvents()
    store.close()


def test_keyboard_note_round_and_stats_persist(application, window):
    widget, store = window
    widget.show_page(1)
    page = widget.pages[1]
    page.stage.setCurrentText("Open strings")
    page.size.setValue(1)
    page.order.setCurrentText("Sequential")
    page.start_round()
    application.processEvents()
    assert page.current.source == Position(6, 0)
    page.text.setFocus()
    QTest.keyClicks(page.text, "E")
    QTest.keyClick(page.text, Qt.Key.Key_Return)
    application.processEvents()
    assert page.revealed and page.checked
    QTest.keyClick(page.session, Qt.Key.Key_4)
    application.processEvents()
    rows = store.attempts()
    assert len(rows) == 1 and rows[0]["correct"]
    assert not page.cards
    widget.show_page(6)
    statistics = widget.pages[6]
    assert Position(6, 0) in statistics.history
    assert "100% correct" in statistics.inspect_text.text()


def test_space_pause_and_closing_a_round(application, window):
    widget, store = window
    widget.show_page(2)
    page = widget.pages[2]
    page.size.setValue(1)
    page.order.setCurrentText("Sequential")
    page.start_round()
    application.processEvents()
    QTest.keyClick(page.session, Qt.Key.Key_Escape)
    assert page.paused_at is not None
    QTest.keyClick(page.session, Qt.Key.Key_Return)
    assert page.paused_at is None
    QTest.keyClick(page.session, Qt.Key.Key_Space)
    application.processEvents()
    assert page.revealed and page.details.isVisible()
    assert page.board.markers
    page.rate(Rating.GOOD)
    assert {r["skill"] for r in store.proficiency(STANDARD.key)} == {"Chord", "Voicing"}


def test_click_to_submit_position_and_keep_execution_separate(application, window):
    widget, store = window
    widget.show_page(1)
    page = widget.pages[1]
    page.stage.setCurrentText("Open strings")
    next(iter(page.kinds.values())).setChecked(False)
    page.size.setValue(1)
    page.order.setCurrentText("Sequential")
    page.start_round()
    application.processEvents()
    pos = page.current.answer[0]
    at = QPointF(*page.board.viewport.project(*point(pos))).toPoint()
    QTest.mouseClick(page.board, Qt.MouseButton.LeftButton, pos=at)
    QTest.keyClick(page.session, Qt.Key.Key_Return)
    assert page.checked
    page.rate(Rating.HARD)
    assert store.position_history(STANDARD.key, "Location recall")[pos][0]["correct"]
    assert not store.position_history(STANDARD.key, "Execution")[pos][0]["correct"]


def test_progression_timing_and_transition_tracking(application, window, monkeypatch):
    class TestMetronome:
        sounds = ()

        def __init__(self):
            self.clicks = []
            self.stops = 0

        def status_message(self):
            return ""

        def play(self, accent):
            self.clicks.append(accent)

        def stop(self):
            self.stops += 1

    widget, store = window
    widget.show_page(3)
    page = widget.pages[3]
    metronome = TestMetronome()
    monkeypatch.setattr("guitar_practice.transitions.Metronome", lambda parent: metronome)
    assert resolve(["Db", "F#"], grouped_chords(STANDARD)) == [Chord(1, "major"), Chord(6, "major")]
    page.repeat.setValue(1)
    page.tempo.setValue(120)
    page.hold.setValue(1)
    page.gap.setValue(1)
    page.metronome.setChecked(True)
    page.start_button.click()
    assert page.title.text() == "Ready to play"
    assert page.play_button.isVisible() and not page.timer.isActive()
    page.tick()
    assert metronome.clicks == []
    page.stop_button.click()
    assert store.daily_time() == {}
    page.start_button.click()
    page.play_button.click()
    application.processEvents()
    assert page.title.text() == "E"
    assert metronome.clicks == [True]
    page.started = monotonic() - 0.55
    page.tick()
    assert page.title.text() == "Change to A"
    assert metronome.clicks == [True, False]
    page.toggle_pause()
    page.toggle_pause()
    assert metronome.clicks == [True, False]
    page.started = monotonic() - 3
    page.tick()
    assert page.title.text() == "E → A"
    page.rate(Rating.AGAIN)
    rows = store.proficiency(STANDARD.key)
    assert len(rows) == 1
    assert rows[0]["label"] == "E → A" and rows[0]["accuracy"] == 0
    assert sum(store.daily_time().values()) == pytest.approx(1.5)


def test_note_practice_keeps_the_chosen_neck_view_across_cards(application, window):
    widget, _ = window
    widget.show_page(1)
    page = widget.pages[1]
    options = page.options
    notes = [Position(6, fret) for fret in (5, 6, 18, 7)]
    cards = [Card(Kind.IDENTIFY, "Name the note.", (p,), STANDARD.pitch(p), source=p) for p in notes]

    def region():
        return options.a.value(), options.b.value()

    page.begin(cards, 0)
    options.a.setValue(4)
    options.b.setValue(8)
    assert region() == (4, 8)
    options.full.click()
    assert options.full.isChecked() and region() == (0, 24)
    page.reveal()
    page.rate(Rating.GOOD)
    assert options.full.isChecked() and region() == (0, 24)
    options.full.click()
    assert not options.full.isChecked() and region() == (4, 8)
    options.orientation.click()
    options.perspective.click()
    assert page.board.vertical and not page.board.player
    assert options.orientation.text() == "Vertical" and options.perspective.text() == "Front view"
    page.reveal()
    page.rate(Rating.GOOD)
    assert region() == (14, 18)
    page.reveal()
    page.rate(Rating.GOOD)
    assert region() == (4, 8) and page.board.vertical and not page.board.player


def test_reconfigure_theme_tuning_and_explorer_click(application, window):
    widget, store = window
    widget.show_page(7)
    settings = widget.pages[7]
    settings.tuning.setCurrentText("Custom")
    settings.custom.setText("D2 A2 D3 G3 B3 E4")
    settings.orientation.setCurrentText("Vertical")
    settings.theme.setCurrentText("Light")
    settings.reference.setValue(432)
    settings.apply()
    persisted = load_preferences(store)
    assert persisted.tuning.pitches[0] == 38
    assert persisted.vertical and persisted.theme == "Light"
    widget.show_page(4)
    application.processEvents()
    explorer = widget.pages[4]
    expected = Position(6, 12)
    at = QPointF(*explorer.board.viewport.project(*point(expected))).toPoint()
    QTest.mouseClick(explorer.board, Qt.MouseButton.LeftButton, pos=at)
    assert explorer.selected == expected
    assert "D3" in explorer.detail.text() and "Fret 12" in explorer.detail.text()


def test_display_scales_apply_independently_and_persist(application, window):
    widget, store = window
    widget.show_page(7)
    settings = widget.pages[7]
    assert load_preferences(store).scale == UIScale()
    initial_font = widget.intro.font().pointSizeF()
    initial_title = widget.heading.font().pixelSize()
    initial_button = widget.nav.button(0).sizeHint().height()
    initial_spacing = widget.shell.spacing()

    settings.font_scale.setValue(125)
    settings.apply_scales_button.click()
    application.processEvents()
    assert widget.intro.font().pointSizeF() == pytest.approx(initial_font * 1.25)
    assert widget.heading.font().pixelSize() == round(initial_title * 1.25)
    assert widget.shell.spacing() == initial_spacing

    settings.ui_scale.setValue(125)
    settings.font_scale.setValue(80)
    settings.apply_scales()
    application.processEvents()
    assert widget.intro.font().pointSizeF() == pytest.approx(initial_font)
    assert widget.nav.button(0).sizeHint().height() > initial_button
    assert widget.shell.spacing() == round(initial_spacing * 1.25)
    assert widget.pages[4].board.minimumHeight() == round(195 * 1.25)
    assert load_preferences(store).scale == UIScale(125, 80)

    settings.reset_scales()
    assert (settings.ui_scale.value(), settings.font_scale.value()) == (100, 100)
    settings.apply_scales()
    application.processEvents()
    assert widget.nav.button(0).sizeHint().height() == initial_button
    assert load_preferences(store).scale == UIScale()


def test_large_scales_keep_display_controls_and_navigation_reachable(application, window):
    widget, _ = window
    widget.resize(960, 600)
    widget.show_page(7)
    settings = widget.pages[7]
    settings.ui_scale.setValue(200)
    settings.font_scale.setValue(150)
    settings.apply_scales()
    application.processEvents()

    assert widget.page_picker.isVisible()
    assert not widget.sidebar.isVisible()
    assert settings.ui_scale.width() > 0
    assert settings.horizontalScrollBar().maximum() == 0
    apply_scales = settings.apply_scales_button
    assert (
        apply_scales.mapTo(settings.viewport(), apply_scales.rect().bottomLeft()).y()
        < settings.viewport().height()
    )
    assert widget.page_picker.currentText() == "Settings"
    widget.show_page(4)
    assert widget.page_picker.currentText() == "Fretboard explorer"


def test_scale_preferences_survive_reopening_the_database(tmp_path):
    path = tmp_path / "practice.sqlite3"
    store = Store(path)
    store.settings({"ui_scale": 175, "font_scale": 110})
    store.close()
    store = Store(path)
    try:
        assert load_preferences(store).scale == UIScale(175, 110)
        store.settings({"ui_scale": -10, "font_scale": "large"})
        assert load_preferences(store).scale == UIScale()
    finally:
        store.close()


def test_chord_overlay_fingers_barre_and_photo_calibration(application, window, tmp_path):
    widget, _ = window
    widget.show_page(5)
    library = widget.pages[5]
    library.search.setText("F")
    items = [library.list.item(i) for i in range(library.list.count())]
    library.list.setCurrentItem(next(item for item in items if item.text() == "F"))
    shape = library.primary.currentData()
    assert shape.barre
    markers, mute = chord_markers(shape, STANDARD)
    assert all(
        marker.finger and marker.label in ("1", "2", "3", "4", "T") for marker in markers.values()
    )
    assert mute == tuple(s.string for s in shape.stops if s.fret is None)
    application.processEvents()
    assert not library.board.grab().isNull()

    image = QImage(800, 200, QImage.Format.Format_RGB32)
    image.fill(QColor("#884422"))
    path = tmp_path / "local-photo.png"
    assert image.save(str(path))
    photo = Photo(str(path), ((0.1, 0.41), (0.85, 0.3), (0.85, 0.67), (0.1, 0.60)))
    photo_image, transform = photo.image_and_transform()
    assert photo_image.width() == 800
    nut = transform.map(QPointF(80, 82))
    last = transform.map(QPointF(680, 134))
    assert (nut.x(), nut.y()) == pytest.approx((0, string_y(6, 0)), abs=1e-8)
    assert (last.x(), last.y()) == pytest.approx((wire(24), string_y(1, wire(24))), abs=1e-8)
    library.board.configure(STANDARD, False, True, photo)
    assert not library.board.grab().isNull()
