from pathlib import Path

import pytest

from segunda_tela.usb.preferences import Preferences, load_preferences, preferences_path, save_preferences
from segunda_tela.usb.video_mode import DEFAULT_MODE, MODES


def test_missing_and_xdg_path(monkeypatch, tmp_path):
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path))
    assert preferences_path() == tmp_path / 'segunda-tela/usb.conf'
    assert load_preferences(preferences_path()) == (Preferences(), None)


@pytest.mark.parametrize('mode', MODES)
@pytest.mark.parametrize('skip', [False, True])
def test_preferences_roundtrip_atomic_private(mode, skip, tmp_path):
    path = tmp_path / 'config/usb.conf'
    expected = Preferences(mode, skip)
    save_preferences(path, expected)
    assert load_preferences(path) == (expected, None)
    assert path.stat().st_mode & 0o777 == 0o600
    assert not list(path.parent.glob('.usb-*'))


@pytest.mark.parametrize('text', [
    'mode=3840x2160@60\nskip_prompt=true\n',
    'skip_prompt=true\n',
    'mode=1920x1200@60\nskip_prompt=yes\n',
    'mode=1920x1200@60\nmode=1280x800@60\n',
    'mode=1920x1200@60\ncommand=something\n',
    'x' * 4097, '',
])
def test_invalid_file_falls_back_and_never_skips_prompt(text, tmp_path):
    path = tmp_path / 'usb.conf'
    path.write_text(text)
    preference, warning = load_preferences(path)
    assert preference == Preferences(DEFAULT_MODE, False) and warning
    assert path.read_text() == text


def test_atomic_failure_preserves_previous_choice(monkeypatch, tmp_path):
    from segunda_tela.usb import preferences
    path = tmp_path / 'usb.conf'
    save_preferences(path, Preferences())
    original = path.read_bytes()
    def fail(*_):
        raise OSError('simulated replace failure')
    monkeypatch.setattr(preferences.os, 'replace', fail)
    with pytest.raises(OSError):
        save_preferences(path, Preferences(MODES[1], True))
    assert path.read_bytes() == original
    assert not list(tmp_path.glob('.usb-*'))


def test_legacy_file_uses_per_mode_defaults(tmp_path):
    from segunda_tela.usb.video_mode import parse_mode
    path = tmp_path / 'usb.conf'
    path.write_text('mode=2160x1856@60\nskip_prompt=true\n')
    saved, warning = load_preferences(path)
    assert warning is None and saved.skip_prompt
    assert saved.scale_for(saved.mode) == 2.0
    assert saved.scale_for(parse_mode('2560x1600@60')) == 1.5
    assert saved.scale_for(DEFAULT_MODE) == 1.0


def test_scales_remembered_independently_across_switches(tmp_path):
    path = tmp_path / 'usb.conf'
    selected = Preferences()
    for index, mode in enumerate(MODES):
        selected = selected.select(mode, (1.0, 1.25, 1.5, 2.0)[index % 4])
    save_preferences(path, selected)
    saved, warning = load_preferences(path)
    assert saved == selected and warning is None
    for index, mode in enumerate(MODES):
        assert saved.scale_for(mode) == (1.0, 1.25, 1.5, 2.0)[index % 4]
    assert path.stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize('entry', [
    'scale.2160x1856@60=1.1', 'scale.2160x1856@60=nan',
    'scale.unknown=1.5', 'scale.2160x1856@60=2\nscale.2160x1856@60=1',
])
def test_invalid_scale_never_auto_starts(entry, tmp_path):
    path = tmp_path / 'usb.conf'
    path.write_text('mode=2160x1856@60\nskip_prompt=true\n' + entry + '\n')
    saved, warning = load_preferences(path)
    assert saved == Preferences() and warning


@pytest.mark.parametrize('value', [True, float('nan'), 1.1, '1.5'])
def test_invalid_direct_scale_is_rejected(value, tmp_path):
    with pytest.raises(ValueError):
        save_preferences(tmp_path / 'usb.conf', Preferences(scales=((str(DEFAULT_MODE), value),)))
