import pytest

from guitar_practice.geometry import INLAYS, SCALE, Viewport, cell, edge, hit, point, string_y, wire
from guitar_practice.music import Position, positions


def test_horizontal_full_neck_uses_wide_viewport_to_space_high_frets():
    view = Viewport(1400, 300, 0, 24)
    along, across = view.scales
    assert along > across
    pos = Position(2, 24)
    x, y = view.project(*point(pos))
    assert 0 < x < view.width and 0 < y < view.height
    assert hit(*view.unproject(x, y), 0, 24) == pos


@pytest.mark.parametrize(
    ("width", "height", "vertical"), [(250, 195, False), (1400, 300, False), (420, 720, True)]
)
@pytest.mark.parametrize("player", [True, False])
def test_full_instrument_outline_fits_inside_the_frame(width, height, vertical, player):
    view = Viewport(width, height, 0, 24, vertical, player)
    # Enclose the silhouette's control points, including the outline stroke.
    for model_x in (-172, wire(24) + 280):
        for model_y in (-191, 195):
            x, y = view.project(model_x, model_y)
            assert 4 < x < width - 4
            assert 4 < y < height - 4


def test_instrument_geometry_uses_equal_tempered_spacing_and_neck_taper():
    assert wire(0) == 0
    assert wire(12) == SCALE / 2
    assert wire(24) == SCALE * 0.75
    assert wire(1) > wire(2) - wire(1)
    assert edge(wire(24)) / edge(0) == pytest.approx(58 / 43)
    assert 1 in INLAYS and 24 in INLAYS


@pytest.mark.parametrize("vertical", [True, False])
@pytest.mark.parametrize("player", [True, False])
@pytest.mark.parametrize(("minimum", "maximum"), [(0, 24), (0, 0), (13, 19)])
def test_viewport_round_trip_for_every_position(vertical, player, minimum, maximum):
    view = Viewport(900, 600, minimum, maximum, vertical, player)
    for pos in positions(minimum=minimum, maximum=maximum):
        x, y = point(pos)
        mapped = view.project(x, y)
        assert view.unproject(*mapped) == pytest.approx((x, y))
        assert hit(*view.unproject(*mapped), minimum, maximum) == pos
    assert hit(wire(minimum), 400, minimum, maximum) is None


def test_fingering_is_immediately_behind_the_wire_on_the_correct_string():
    for pos in positions(minimum=1):
        a, b = cell(pos.fret)
        x, y = point(pos, finger=True)
        assert a + (b - a) * 0.5 < x < b
        assert b - x <= 6.5
        assert y == string_y(pos.string, x)
        assert hit(x, y, 0, 24) == pos
    assert point(Position(1, 0), finger=True) == point(Position(1, 0))
