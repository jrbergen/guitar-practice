"""App-level size and text multipliers, expressed in Qt logical pixels."""

from dataclasses import dataclass

DEFAULT_SCALE = 100
UI_SCALE_RANGE = (75, 200)
FONT_SCALE_RANGE = (75, 150)


@dataclass(frozen=True)
class UIScale:
    master: int = DEFAULT_SCALE
    font: int = DEFAULT_SCALE

    @property
    def factor(self) -> float:
        return self.master / 100

    @property
    def font_factor(self) -> float:
        return self.factor * self.font / 100

    def pixels(self, value: int) -> int:
        return round(value * self.factor)

    def text_pixels(self, value: int) -> int:
        return round(value * self.font_factor)
