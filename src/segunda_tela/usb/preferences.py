"""Data-only USB preferences: closed modes, strict booleans, atomic user writes."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import os
from pathlib import Path
import tempfile

from .video_mode import DEFAULT_MODE, VideoMode, parse_mode


@dataclass(frozen=True)
class Preferences:
    mode: VideoMode = DEFAULT_MODE
    skip_prompt: bool = False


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
            if not separator or key not in ('mode', 'skip_prompt') or key in values:
                raise ValueError('chave inválida ou duplicada')
            values[key] = value
        mode = parse_mode(values['mode'])
        boolean = values.get('skip_prompt', 'false')
        if boolean not in ('true', 'false'):
            raise ValueError('skip_prompt precisa ser true ou false')
        return Preferences(mode, boolean == 'true'), None
    except FileNotFoundError:
        return Preferences(), None
    except (OSError, UnicodeError, ValueError, KeyError, argparse.ArgumentTypeError):
        return Preferences(), 'Preferência USB inválida ou ilegível; escolha o modo novamente.'


def save_preferences(path: Path, preferences: Preferences) -> None:
    # Validate even direct callers; never source/eval a configuration file.
    mode = parse_mode(str(preferences.mode))
    if type(preferences.skip_prompt) is not bool:
        raise ValueError('skip_prompt precisa ser booleano')
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent,
                                         prefix='.usb-', delete=False) as target:
            temporary = Path(target.name)
            target.write(f'mode={mode}\nskip_prompt={str(preferences.skip_prompt).lower()}\n')
            target.flush()
            os.fsync(target.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
