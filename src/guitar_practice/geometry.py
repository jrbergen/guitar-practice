"""GRG170DX scale geometry and reversible viewport coordinates."""

from __future__ import annotations

from dataclasses import dataclass

from .music import FRETS, STRINGS, Position

SCALE = 648.0
NUT_WIDTH = 43.0
FRET24_WIDTH = 58.0
GAUGES = (42, 32, 24, 16, 11, 9)
INLAYS = (1, 3, 5, 7, 9, 12, 15, 17, 19, 21, 24)
TRANSVERSE = 2.35  # Enlarge across the strings for readable finger markers.


def wire(fret: int) -> float:
    return SCALE * (1 - 2 ** (-fret / 12))


def edge(x: float) -> float:
    t = min(1.0, max(0.0, x / wire(FRETS)))
    return (NUT_WIDTH + (FRET24_WIDTH - NUT_WIDTH) * t) * TRANSVERSE / 2


def string_y(string: int, x: float) -> float:
    return (3.5 - string) * (2 * edge(x) - 13 * TRANSVERSE) / 5


def cell(fret: int) -> tuple[float, float]:
    return (-32.0, 0.0) if fret == 0 else (wire(fret - 1), wire(fret))


def point(position: Position, finger: bool = False) -> tuple[float, float]:
    a, b = cell(position.fret)
    x = b - min(6.5, (b - a) * 0.27) if finger and position.fret else (a + b) / 2
    return x, string_y(position.string, x)


def hit(x: float, y: float, minimum: int, maximum: int) -> Position | None:
    if x < cell(minimum)[0] or x > wire(maximum) or abs(y) > edge(x):
        return None
    fret = next(fret for fret in range(minimum, maximum + 1) if x <= wire(fret))
    string = min(STRINGS, key=lambda value: abs(y - string_y(value, x)))
    return Position(string, fret)


@dataclass(frozen=True)
class Viewport:
    width: float
    height: float
    minimum: int
    maximum: int
    vertical: bool = False
    player: bool = True

    @property
    def model_box(self) -> tuple[float, float, float]:
        if (self.minimum, self.maximum) == (0, FRETS):
            # Include the body's outer control points and outline stroke.
            return -178.0, wire(FRETS) + 282.0, 205.0
        left = -73.0 if self.minimum == 0 else cell(self.minimum)[0] - 59.0
        right = wire(self.maximum) + 32.0
        return left, right, 119.0

    @property
    def scales(self) -> tuple[float, float]:
        left, right, half = self.model_box
        along, across = (self.height, self.width) if self.vertical else (self.width, self.height)
        width_fit = (along - 22) / (right - left)
        height_fit = (across - 18) / (half * 2)
        scale = max(0.01, min(width_fit, height_fit))
        # Use the horizontal window for fret spacing even when its height limits the neck width.
        zoom = (self.minimum, self.maximum) != (0, FRETS)
        along_scale = min(width_fit, scale * 2.45) if zoom or not self.vertical else scale
        return max(0.01, along_scale), scale

    def project(self, x: float, y: float) -> tuple[float, float]:
        left, right, _ = self.model_box
        along_scale, across_scale = self.scales
        along = (x - (left + right) / 2) * along_scale
        across = y * across_scale * (1 if self.player else -1)
        if self.vertical:
            return self.width / 2 - across, self.height / 2 + along
        return self.width / 2 + along, self.height / 2 + across

    def unproject(self, x: float, y: float) -> tuple[float, float]:
        left, right, _ = self.model_box
        dx, dy = x - self.width / 2, y - self.height / 2
        along, across = (dy, -dx) if self.vertical else (dx, dy)
        along_scale, across_scale = self.scales
        return (left + right) / 2 + along / along_scale, across / across_scale * (
            1 if self.player else -1
        )

    def marker_radius(self, pos: Position, maximum: float = 15) -> float:
        left, right = cell(pos.fret)
        x, y = point(pos)
        adjacent = pos.string - 1 if pos.string > 1 else 2
        gap = abs(y - string_y(adjacent, x))
        along, across = self.scales
        return max(3.0, min(maximum, gap * across * 0.45, (right - left) * along * 0.48))
