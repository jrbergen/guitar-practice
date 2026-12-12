import os
from dataclasses import replace
from time import monotonic
from unittest.mock import Mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QInputDialog, QLabel, QMessageBox, QStyle, QStyleOptionSlider

from guitar_practice.app import MainWindow, load_preferences
from guitar_practice.chords import Chord, grouped_chords
from guitar_practice.exercises import Card, Kind
from guitar_practice.fretboard import Photo, chord_markers
from guitar_practice.geometry import point, string_y, wire
from guitar_practice.learning import Rating
from guitar_practice.music import STANDARD, TUNINGS, Position
from guitar_practice.scaling import UIScale
from guitar_practice.store import STANDARD_PROFILE, Attempt, Store
from guitar_practice.transitions import resolve
from guitar_practice.voicing_difficulty import voicing_difficulty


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
    page.octave.setChecked(True)
    page.size.setValue(1)
    page.order.setCurrentText("Sequential")
    page.start_round()
    application.processEvents()
    assert page.current.source == Position(6, 0)
    page.text.setFocus()
    QTest.keyClicks(page.text, "E2")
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


def test_note_ratings_accept_number_row_and_keypad_from_the_header(application, window):
    widget, store = window
    widget.show_page(1)
    page = widget.pages[1]
    page.stage.setCurrentText("Open strings")
    page.size.setValue(8)
    page.order.setCurrentText("Sequential")
    page.start_round()
    application.processEvents()

    keys = (Qt.Key.Key_1, Qt.Key.Key_2, Qt.Key.Key_3, Qt.Key.Key_4)
    for modifier in (Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.KeypadModifier):
        for key in keys:
            page.reveal()
            widget.full_button.setFocus()
            assert application.focusWidget() is widget.full_button
            QTest.keyClick(widget.full_button, key, modifier)
    assert [row["rating"] for row in store.attempts()] == [1, 2, 3, 4] * 2
    assert not page.cards


def test_space_pause_and_closing_a_round(application, window):
    widget, store = window
    widget.show_page(2)
    page = widget.pages[2]
    page.size.setValue(1)
    page.order.setCurrentText("Sequential")
    page.start_round()
    application.processEvents()
    assert page.reveal_button.isVisible() and not page.board.isVisible()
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


def test_guided_chords_show_fingerings_immediately_and_log_unscored_time(application, window):
    widget, store = window
    widget.show_page(2)
    page = widget.pages[2]
    page.mode.setCurrentText("Guided")
    page.guided_selection.setCurrentText("60s rock")
    page.guided_size.setValue(2)
    page.start_button.click()
    application.processEvents()

    assert page.current.chord.symbol == "E"
    assert page.board.isVisible() and page.board.markers
    assert page.details.isVisible() and page.details.tab.text()
    first_note = page.details.about.text()
    assert first_note
    assert not page.reveal_button.isVisible() and not page.rating_box.isVisible()
    assert not page.previous_button.isEnabled()
    QTest.keyClick(page.session, Qt.Key.Key_Space)
    assert page.current.chord.symbol == "A"
    assert page.details.about.text() != first_note
    assert page.voicing_pick.count() == len(page.current.shapes) > 1
    page.voicing_pick.setCurrentIndex(1)
    assert page.shown == page.current.shapes[1]
    QTest.keyClick(page.session, Qt.Key.Key_Backspace)
    assert page.current.chord.symbol == "E"
    QTest.keyClick(page.session, Qt.Key.Key_Return)
    assert page.current.chord.symbol == "A"
    page.next_button.click()

    assert not page.cards and "Guided round ended" in page.status.text()
    assert store.attempts() == [] and store.reviews(STANDARD.key) == {}
    assert sum(store.daily_time().values()) > 0
    assert store.get("chord_practice_mode") == "Guided"
    assert store.get("guided_chord_round") == ["60s rock", 2, False]


def test_power_chord_prompt_and_about_section_in_practice_and_library(application, window):
    widget, _ = window
    widget.show_page(2)
    practice = widget.pages[2]
    practice.category.setCurrentText("Power chords")
    practice.order.setCurrentText("Sequential")
    practice.start_round()
    application.processEvents()

    assert practice.current.chord.symbol == "E5"
    assert "E5 (power chord)" in practice.question.text()
    assert not practice.details.about.isVisible()
    QTest.keyClick(practice.session, Qt.Key.Key_Space)
    assert practice.details.about.isVisible()
    assert "E and B" in practice.details.about.text()

    widget.show_page(5)
    library = widget.pages[5]
    library.search.setText("E5")
    assert library.current.symbol == "E5"
    assert library.details.about.isVisible()
    assert library.details.about.text() == practice.details.about.text()
    library.search.setText("Cmaj7")
    assert library.current.symbol == "Cmaj7"
    assert "semitone below the next C" in library.details.about.text()


def test_chord_library_notes_follow_alternate_fingerings(application, window):
    widget, _ = window
    widget.show_page(5)
    library = widget.pages[5]
    library.search.setText("D/F#")
    application.processEvents()

    assert library.primary.count() == 2
    chord_note = library.details.about.text()
    index_note = library.details.voicing_about.text()
    assert "The index" in index_note
    assert library.details.voicing_about.isVisible()
    assert library.details.about.fontInfo().pixelSize() < library.details.notes.fontInfo().pixelSize()
    assert library.details.about.geometry().bottom() < library.details.voicing_about.geometry().top()

    library.primary.setCurrentIndex(1)
    assert "The thumb" in library.details.voicing_about.text()
    assert library.details.about.text() == chord_note
    library.compare.setCurrentIndex(1)
    assert library.alt_details.voicing_about.isVisible()
    assert library.alt_details.voicing_about.text() == index_note

    library.search.setText("no such chord")
    assert not library.details.voicing_about.isVisible()
    assert not library.alt_details.voicing_about.isVisible()


def test_chord_library_difficulty_bars_follow_selected_and_comparison_voicings(application, window):
    widget, _ = window
    widget.show_page(5)
    library = widget.pages[5]
    library.list.setCurrentItem(library.list.findItems("F", Qt.MatchFlag.MatchExactly)[0])
    application.processEvents()

    panel = library.details.difficulty_panel
    assert panel.isVisible()
    assert panel.geometry().left() > library.details.about.geometry().right()
    assert panel.geometry().left() > library.details.voicing_about.geometry().right()
    assert len(panel.bars) == 6
    assert panel.values["barre_width"].text() == "1/5"

    library.primary.setCurrentIndex(1)
    application.processEvents()
    assert panel.values["barre_width"].text() == "5/5"
    note = library.details.voicing_about
    assert note.height() >= note.heightForWidth(note.width())
    bar = panel.bars["barre_width"]
    rendered = bar.grab().toImage()
    for index, color in enumerate(bar.COLORS):
        x = int((index + 0.35) * rendered.width() / 5)
        assert rendered.pixelColor(x, rendered.height() // 2) == QColor(color)

    library.compare.setCurrentIndex(1)
    comparison = library.alt_details.difficulty_panel
    assert comparison.isVisible()
    assert comparison.values["barre_width"].text() == "1/5"

    library.list.setCurrentItem(library.list.findItems("D", Qt.MatchFlag.MatchExactly)[0])
    assert panel.values["barre_width"].text() == panel.values["barre_reach"].text() == "0/5"
    assert panel.bars["barre_width"].accessibleDescription() == "0 out of 5"
    rendered = bar.grab().toImage()
    assert rendered.pixelColor(4, rendered.height() // 2) == bar.palette().mid().color()


def test_chord_library_sorts_by_default_voicing_and_preserves_selection(application, window):
    widget, _ = window
    widget.show_page(5)
    library = widget.pages[5]

    def symbols():
        return [library.list.item(index).text() for index in range(library.list.count())]

    def difficulty_order(descending=False):
        alphabetical_chords = sorted(library.groups, key=lambda chord: chord.symbol)
        ordered_chords = sorted(
            alphabetical_chords,
            key=lambda chord: voicing_difficulty(library.groups[chord][0]),
            reverse=descending,
        )
        return [chord.symbol for chord in ordered_chords]

    assert library.sort_button.menu() is None
    sort_label = library.sort_button.parentWidget().findChild(QLabel)
    assert sort_label.text() == "Sort by:"
    assert sort_label.geometry().bottom() < library.sort_button.geometry().top()
    assert library.sort_button.geometry().bottom() < library.list.geometry().top()
    alphabetical = symbols()
    assert library.sort_button.text() == "Alphabetical"
    assert alphabetical == sorted(alphabetical)
    library.list.setCurrentRow(alphabetical.index("G"))
    assert library.primary.currentData() == library.groups[library.current][0]
    library.primary.setCurrentIndex(1)
    library.compare.setCurrentIndex(1)
    primary = library.primary.currentData()
    comparison = library.compare.currentData()

    QTest.mouseClick(library.sort_button, Qt.MouseButton.LeftButton)
    ordered = symbols()
    assert library.sort_button.text() == "Difficulty (incr.)"
    assert ordered == difficulty_order()
    assert ordered.index("D") < ordered.index("C")
    assert ordered.index("A") < ordered.index("G") < ordered.index("F") < ordered.index("Am9")
    # B's alternate voicing scores below Cmaj9, but its default voicing scores above it.
    by_symbol = {chord.symbol: shapes for chord, shapes in library.groups.items()}
    assert min(map(voicing_difficulty, by_symbol["B"])) < voicing_difficulty(by_symbol["Cmaj9"][0])
    assert ordered.index("Cmaj9") < ordered.index("B")

    QTest.keyClick(library.sort_button, Qt.Key.Key_Space)
    assert library.sort_button.text() == "Difficulty (decr.)"
    assert symbols() == difficulty_order(descending=True)
    assert library.list.currentItem().text() == "G"
    assert library.primary.currentData() == primary
    assert library.compare.currentData() == comparison

    library.filter.setCurrentText("Major / minor barre")
    assert symbols() == difficulty_order(descending=True)
    assert library.primary.currentData() == library.groups[library.current][0]
    library.search.setText("minor")
    assert symbols() and all(symbol.endswith("m") for symbol in symbols())
    QTest.mouseClick(library.sort_button, Qt.MouseButton.LeftButton)
    assert library.sort_button.text() == "Alphabetical"
    assert symbols() == sorted(symbols())


def test_backspace_revisits_the_previous_recall_chord_without_rating_it_again(application, window):
    widget, store = window
    widget.show_page(2)
    page = widget.pages[2]
    page.size.setValue(3)
    page.limit_control.setValue(10)
    page.order.setCurrentText("Sequential")
    page.start_round()
    application.processEvents()

    first = page.current
    QTest.keyClick(page.session, Qt.Key.Key_Space)
    QTest.keyClick(page.session, Qt.Key.Key_3)
    second = page.current
    assert first != second and len(store.attempts()) == 1
    QTest.keyClick(page.session, Qt.Key.Key_Backspace)
    assert page.current == first and page.details.isVisible()
    assert not page.rating_box.isVisible()
    assert "Already rated" in page.counter.text()
    page.started_at = monotonic() - 11
    page.tick()
    QTest.keyClick(page.session, Qt.Key.Key_4)
    QTest.keyClick(page.session, Qt.Key.Key_Backspace)
    assert page.current == first and len(store.attempts()) == 1
    QTest.keyClick(page.session, Qt.Key.Key_Return)
    assert page.current == second and not page.revealed
    assert page.reveal_button.isVisible()
    page.previous_button.click()
    page.end_button.click()
    assert page.status.text() == "Round ended · 1 of 3 cards rated."


def test_fretboard_legends_follow_the_visible_markers(application, window):
    widget, _ = window
    widget.show_page(1)
    notes = widget.pages[1]
    notes.start_round()
    application.processEvents()
    legend = notes.board_view.legend
    assert legend.isVisible()
    assert all(text in legend.text() for text in ("Answer", "Prompt&nbsp;note", "Your&nbsp;guess"))

    widget.show_page(2)
    chords = widget.pages[2]
    chords.start_round()
    legend = chords.board_view.legend
    assert not legend.isVisible()
    chords.reveal()
    assert legend.isVisible()
    chord_text = legend.text()
    assert all(
        text in chord_text
        for text in ("Root&nbsp;note", "Other&nbsp;chord&nbsp;note", "Skip&nbsp;string")
    )

    widget.show_page(3)
    transitions = widget.pages[3]
    transitions.prepare()
    transitions.begin()
    assert transitions.board_view.legend.isVisible()
    assert transitions.board_view.legend.text() == chord_text

    widget.show_page(4)
    explorer = widget.pages[4]
    explorer.mode.setCurrentText("Scale")
    assert explorer.board_view.legend.isVisible()
    assert "Other&nbsp;scale&nbsp;notes" in explorer.board_view.legend.text()
    explorer.mode.setCurrentText("Chord shape")
    assert explorer.board_view.legend.text() == chord_text

    widget.show_page(5)
    library = widget.pages[5]
    assert library.board_view.legend.isVisible()
    assert library.board_view.legend.text() == chord_text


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


def test_metronome_slider_selects_exact_bpms_and_tone_button_cycles(application, window):
    widget, _ = window
    widget.resize(780, 600)
    next(button for button in widget.nav.buttons() if button.text() == "Metronome").click()
    page = widget.stack.currentWidget()
    slider = page.tempo

    for scale in (UIScale(), UIScale(200, 150)):
        widget.save_scale(scale)
        application.processEvents()
        assert page.horizontalScrollBar().maximum() == 0
        assert (slider.minimum(), slider.maximum(), slider.singleStep()) == (10, 300, 1)
        for bpm in range(10, 301):
            slider.setValue(bpm)
            option = QStyleOptionSlider()
            slider.initStyleOption(option)
            handle = slider.style().subControlRect(
                QStyle.CC_Slider, option, QStyle.SC_SliderHandle, slider
            )
            slider.setValue(300 if bpm < 155 else 10)
            QTest.mouseClick(slider, Qt.MouseButton.LeftButton, pos=handle.center())
            assert slider.value() == bpm
        assert page.tempo_value.text() == "300 BPM"
        assert page.timer.interval() == 200

    QTest.keyClick(slider, Qt.Key.Key_Left)
    assert slider.value() == 299
    option = QStyleOptionSlider()
    slider.initStyleOption(option)
    handle = slider.style().subControlRect(QStyle.CC_Slider, option, QStyle.SC_SliderHandle, slider)
    left = handle.center()
    left.setX(0)
    QTest.mousePress(slider, Qt.MouseButton.LeftButton, pos=handle.center())
    QTest.mouseMove(slider, left)
    QTest.mouseRelease(slider, Qt.MouseButton.LeftButton, pos=left)
    assert page.tempo_value.text() == "10 BPM"
    assert page.timer.interval() == 6000

    assert page.tone.text() == "Tone · Medium"
    for tone in ("High", "Low", "Medium"):
        page.tone.click()
        assert page.tone.text() == f"Tone · {tone}"


def test_metronome_beat_controls_share_tempo_and_playback(window, monkeypatch):
    widget, _ = window
    drums = Mock()
    drums.status_message.return_value = ""
    monkeypatch.setattr("guitar_practice.metronome.DrumPlayback", lambda parent: drums)
    next(button for button in widget.nav.buttons() if button.text() == "Metronome").click()
    page = widget.stack.currentWidget()
    assert not page.beat.isEnabled() and page.tone.isEnabled()

    page.genre.setCurrentText("Prog metal")
    assert page.beat.count() == 10 and not page.tone.isEnabled()
    assert page.beat.currentText().endswith("7/8")
    page.playback_button.click()
    drums.play.assert_called_with(page.beat.currentData(), 120)
    assert page.playback_button.text() == "Stop"

    page.tempo.setValue(185)
    drums.play.assert_called_with(page.beat.currentData(), 185, delay_ms=150)
    page.beat.setCurrentIndex(page.beat.count() - 1)
    assert page.beat.currentText().endswith("7/8 + 4/4")
    drums.play.assert_called_with(page.beat.currentData(), 185)
    widget.nav.button(0).click()
    drums.stop.assert_called_once()
    assert page.playback_button.text() == "Start"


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


def test_fullscreen_restores_maximized_and_normal_window_states(application, window):
    widget, _ = window
    widget.resize(1020, 680)
    application.processEvents()
    normal_size = widget.size()

    widget.showMaximized()
    application.processEvents()
    assert widget.isMaximized()
    widget.full_button.click()
    assert widget.isFullScreen()
    widget.full_button.click()
    application.processEvents()
    assert widget.isMaximized() and not widget.isFullScreen()
    assert widget.full_button.text() == "Full screen"

    widget.showNormal()
    application.processEvents()
    widget.full_button.click()
    assert widget.isFullScreen()
    widget.full_button.click()
    application.processEvents()
    assert not widget.isMaximized() and not widget.isFullScreen()
    assert widget.size() == normal_size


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


def test_scale_practice_mixes_scales_and_frets_and_saves_ratings(application, window):
    widget, store = window
    widget.nav.button(8).click()
    page = widget.stack.currentWidget()
    page.first.setValue(5)
    page.last.setValue(6)
    page.size.setValue(4)
    page.order.setCurrentText("Sequential")
    page.start_button.click()
    application.processEvents()
    assert {(card.name, card.start.fret) for card in page.cards} == {
        (name, fret) for name in ("Major", "Minor pentatonic") for fret in (5, 6)
    }
    first = page.current
    assert set(page.board.markers) == {first.start}
    assert not page.pattern_details.isVisible()
    QTest.keyClick(page.session, Qt.Key.Key_Space)
    assert set(page.board.markers) == set(first.path)
    assert page.pattern_details.isVisible()
    assert "String 6" in page.pattern_details.text()
    QTest.keyClick(page.session, Qt.Key.Key_3)
    assert page.current != first
    alex = store.create_profile("Alex")
    widget.select_user(alex.id)
    assert not page.cards
    assert store.attempts() == []
    widget.select_user(STANDARD_PROFILE.id)
    assert store.attempts()[0]["skill"] == "Scale"
    assert first.key in store.reviews(STANDARD.key)


def test_scale_explorer_updates_immediately_and_handles_unplayable_starts(application, window):
    widget, store = window
    widget.show_page(9)
    page = widget.stack.currentWidget()
    assert page.title.text() == "A major"
    assert len(page.board.markers) == 8
    page.scale.setCurrentText("Minor pentatonic")
    page.octaves.setValue(2)
    assert page.title.text() == "A minor pentatonic"
    assert len(page.board.markers) == 11

    widget.save_preferences(replace(widget.settings, tuning=TUNINGS["Drop D"]))
    assert page.title.text() == "G minor pentatonic"
    assert len(page.board.markers) == 11
    application.processEvents()
    start = Position(5, 5)
    x, y = page.board.viewport.project(*point(start))
    QTest.mouseClick(page.board, Qt.MouseButton.LeftButton, pos=QPointF(x, y).toPoint())
    assert page.string.currentData() == start.string
    assert page.fret.value() == start.fret
    assert page.title.text() == "D minor pentatonic"

    page.string.setCurrentIndex(page.string.findData(1))
    page.fret.setValue(24)
    assert "No pattern fits" in page.title.text()
    assert set(page.board.markers) == {Position(1, 24)}
    assert store.attempts() == []


def test_create_and_switch_users_keep_an_open_round_with_its_original_user(window, monkeypatch):
    widget, store = window
    assert widget.user_picker.currentText() == STANDARD_PROFILE.name
    assert widget.confirm_startup_user()
    widget.show_page(7)
    monkeypatch.setattr(QInputDialog, "getText", lambda *args: ("Alex", True))
    widget.pages[7].users.add_user()
    alex = store.active_profile
    assert alex.name == "Alex"
    assert widget.user_picker.currentText() == "Alex"
    widget.show_page(1)
    page = widget.pages[1]
    page.size.setValue(2)
    page.start_round()
    page.reveal()
    page.rate(Rating.GOOD)
    assert page.cards

    i = widget.user_picker.findData(STANDARD_PROFILE.id)
    widget.user_picker.setCurrentIndex(i)
    widget.user_picker.activated.emit(i)
    assert store.active_profile == STANDARD_PROFILE
    assert store.attempts() == [] and store.daily_time() == {}
    assert not page.cards
    widget.select_user(alex.id)
    assert store.active_profile == alex
    assert len(store.attempts()) == 1
    assert sum(store.daily_time().values()) > 0


def test_startup_user_confirmation_is_modal_and_cannot_be_dismissed(application, window):
    widget, store = window
    alex = store.create_profile("Alex")
    widget.select_user(alex.id)
    observed = {}

    def choose_standard():
        dialog = application.activeModalWidget()
        observed["modality"] = dialog.windowModality()
        observed["prefilled"] = dialog.picker.currentText()
        QTest.keyClick(dialog, Qt.Key.Key_Escape)
        observed["visible_after_escape"] = dialog.isVisible()
        observed["closed"] = dialog.close()
        dialog.picker.setCurrentIndex(dialog.picker.findData(STANDARD_PROFILE.id))
        observed["before_continue"] = store.active_profile
        dialog.confirm_button.click()

    QTimer.singleShot(0, choose_standard)
    assert widget.confirm_startup_user()
    assert observed == {
        "modality": Qt.WindowModality.ApplicationModal,
        "prefilled": "Alex",
        "visible_after_escape": True,
        "closed": False,
        "before_continue": alex,
    }
    assert store.active_profile == STANDARD_PROFILE
    assert widget.user_picker.currentText() == STANDARD_PROFILE.name


def test_user_statistics_reset_requires_confirmation(application, window):
    widget, store = window
    alex = store.create_profile("Alex")
    attempt = Attempt("E", "E major", "Chord", Rating.GOOD, True, 2)
    widget.select_user(alex.id)
    store.record(STANDARD.key, (attempt,), 6)
    widget.select_user(STANDARD_PROFILE.id)
    store.record(STANDARD.key, (attempt,), 9)
    widget.show_page(7)
    users = widget.pages[7].users
    users.picker.setCurrentIndex(users.picker.findData(alex.id))
    messages = []

    def respond(accept: bool):
        dialog = application.activeModalWidget()
        messages.append(dialog.text())
        if accept:
            next(
                b
                for b in dialog.buttons()
                if dialog.buttonRole(b) == QMessageBox.ButtonRole.DestructiveRole
            ).click()
        else:
            dialog.button(QMessageBox.StandardButton.Cancel).click()

    QTimer.singleShot(0, lambda: respond(False))
    users.confirm_reset(today_only=False)
    store.select_profile(alex.id)
    assert len(store.attempts()) == 1
    store.select_profile(STANDARD_PROFILE.id)

    QTimer.singleShot(0, lambda: respond(True))
    users.confirm_reset(today_only=True)
    assert messages == ["Delete all practice history for Alex?", "Delete today’s statistics for Alex?"]
    assert store.active_profile == STANDARD_PROFILE
    assert len(store.attempts()) == 1
    widget.select_user(alex.id)
    assert store.attempts() == [] and store.daily_time() == {}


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
