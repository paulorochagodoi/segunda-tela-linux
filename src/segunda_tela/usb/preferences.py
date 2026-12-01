"""Data-only USB preferences: closed modes, strict booleans, atomic user writes."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import os
from pathlib import Path
import tempfile

from .video_mode import DEFAULT_MODE, SCALES, VideoMode, parse_mode, parse_scale


@dataclass(frozen=True)
class Preferences:
    mode: VideoMode = DEFAULT_MODE
    skip_prompt: bool = False
    scales: tuple[tuple[str, float], ...] = ()

    def scale_for(self, mode: VideoMode) -> float:
        return dict(self.scales).get(str(mode), mode.default_scale)

    def select(self, mode: VideoMode, scale: float, skip_prompt: bool = False) -> Preferences:
        if type(scale) not in (int, float) or scale not in SCALES:
            raise ValueError('escala USB inválida')
        scales = dict(self.scales)
        scales[str(mode)] = float(scale)
        return Preferences(mode, skip_prompt, tuple(sorted(scales.items())))


def preferences_path() -> Path:
    return Path(os.environ.get('XDG_CONFIG_HOME', Path.home() / '.config')) / 'segunda-tela/usb.conf'


def load_preferences(path: Path) -> tuple[Preferences, str | None]:
    try:
        with path.open(encoding='utf-8') as source:
            text = source.read(4097)
        if len(text) > 4096:
            raise ValueError('arquivo grande demais')
        values = {}
        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            key, separator, value = line.partition('=')
            key, value = key.strip(), value.strip()
            if not separator or (key not in ('mode', 'skip_prompt') and not key.startswith('scale.')) or key in values:
                raise ValueError('chave inválida ou duplicada')
            values[key] = value
        mode = parse_mode(values['mode'])
        boolean = values.get('skip_prompt', 'false')
        if boolean not in ('true', 'false'):
            raise ValueError('skip_prompt precisa ser true ou false')
        scales = []
        for key, value in values.items():
            if key.startswith('scale.'):
                selected = parse_mode(key.removeprefix('scale.'))
                scales.append((str(selected), parse_scale(value)))
        return Preferences(mode, boolean == 'true', tuple(sorted(scales))), None
    except FileNotFoundError:
        return Preferences(), None
    except (OSError, UnicodeError, ValueError, KeyError, argparse.ArgumentTypeError):
        return Preferences(), 'Preferência USB inválida ou ilegível; escolha o modo novamente.'


def save_preferences(path: Path, preferences: Preferences) -> None:
    # Validate even direct callers; never source/eval a configuration file.
    mode = parse_mode(str(preferences.mode))
    if type(preferences.skip_prompt) is not bool:
        raise ValueError('skip_prompt precisa ser booleano')
    seen = set()
    for key, scale in preferences.scales:
        parse_mode(key)
        if key in seen or type(scale) not in (int, float) or scale not in SCALES:
            raise ValueError('escala USB inválida ou duplicada')
        seen.add(key)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent,
                                         prefix='.usb-', delete=False) as target:
            temporary = Path(target.name)
            target.write(f'mode={mode}\nskip_prompt={str(preferences.skip_prompt).lower()}\n')
            for key, scale in sorted(preferences.scales):
                target.write(f'scale.{key}={scale:g}\n')
            target.flush()
            os.fsync(target.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
