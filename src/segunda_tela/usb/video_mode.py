"""Closed USB video modes shared by host CLI and (later) launcher preferences."""
from __future__ import annotations

import argparse
from dataclasses import dataclass

_LEVELS = {
    (1920, 1200, 60): 50,
    (1920, 1080, 60): 42,
    (2560, 1600, 60): 51,
    (1280, 800, 60): 41,
    (2160, 1856, 60): 51,
    (1080, 928, 60): 41,
    (2880, 1800, 60): 52,
}


SCALES = (1.0, 1.25, 1.5, 2.0)


def parse_scale(value: str) -> float:
    choices = {"1": 1.0, "1.0": 1.0, "1.25": 1.25, "1.5": 1.5, "2": 2.0, "2.0": 2.0}
    if value not in choices:
        raise argparse.ArgumentTypeError("escala USB inválida; escolha 1, 1.25, 1.5 ou 2")
    return choices[value]


@dataclass(frozen=True)
class VideoMode:
    width: int
    height: int
    fps: int = 60

    def __post_init__(self) -> None:
        if any(type(value) is not int for value in self.timing) or self.timing not in _LEVELS:
            raise ValueError(f"modo USB não suportado: {self}")

    @property
    def default_scale(self) -> float:
        if self.timing == (2160, 1856, 60):
            return 2.0
        if self.timing in ((2560, 1600, 60), (2880, 1800, 60)):
            return 1.5
        return 1.0

    @property
    def timing(self) -> tuple[int, int, int]:
        return self.width, self.height, self.fps

    @property
    def frame_bytes(self) -> int:
        return self.width * self.height * 4  # EVDI RGBx

    @property
    def level_idc(self) -> int:
        return _LEVELS[self.timing]

    @property
    def level(self) -> str:
        return f"{self.level_idc // 10}.{self.level_idc % 10}"

    @property
    def gst_level(self) -> str:
        return self.level.removesuffix(".0")

    @property
    def encoder_levels(self) -> str:
        # VA may select minimum High 4.0 for the small modes, even with a
        # downstream 4.1 request. Accept that stricter subset and lift the
        # SPS declaration to 4.1 before sending (see wire_parameter_sets).
        return "{4,4.1}" if self.level_idc == 41 else self.gst_level

    def __str__(self) -> str:
        return f"{self.width}x{self.height}@{self.fps}"


MODES = tuple(VideoMode(*timing) for timing in _LEVELS)
DEFAULT_MODE = MODES[0]


def parse_mode(value: str) -> VideoMode:
    for mode in MODES:
        if value == str(mode):
            return mode
    raise argparse.ArgumentTypeError("modo USB inválido; escolha: " + ", ".join(map(str, MODES)))
