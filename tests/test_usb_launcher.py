"""No real ADB, display, sockets, host or dialogs: exercise launcher ownership."""
import runpy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

ROOT = Path(__file__).resolve().parents[1]


def launcher(monkeypatch, tmp_path):
    ns = runpy.run_path(str(ROOT / 'packaging/usb/segunda-tela-usb'))
    main = ns['main']
    g = main.__globals__
    monkeypatch.setenv('XDG_STATE_HOME', str(tmp_path))
    monkeypatch.setattr(g['sys'], 'argv', ['segunda-tela-usb'])
    monkeypatch.setattr(g['shutil'], 'which', lambda _name: '/fake/tool')
    calls = []
    def run(args, **kwargs):
        calls.append(args)
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(g['subprocess'], 'run', run)
    probe = Mock()
    probe.__enter__ = Mock(return_value=probe)
    probe.__exit__ = Mock(return_value=False)
    monkeypatch.setattr(g['socket'], 'socket', lambda: probe)
    return main, g, calls, probe


def test_busy_port_preserves_existing_session(monkeypatch, tmp_path):
    main, g, calls, probe = launcher(monkeypatch, tmp_path)
    probe.bind.side_effect = OSError('occupied')
    assert main() == 1
    assert not any(cmd[0] == 'adb' for cmd in calls)
    assert 'preservada' in calls[-1][-1]


def test_failed_reverse_never_removes_foreign_tunnel(monkeypatch, tmp_path):
    main, g, calls, _ = launcher(monkeypatch, tmp_path)
    original = g['subprocess'].run
    def run(cmd, **kwargs):
        if 'reverse' in cmd:
            calls.append(cmd)
            raise g['subprocess'].CalledProcessError(1, cmd)
        return original(cmd, **kwargs)
    monkeypatch.setattr(g['subprocess'], 'run', run)
    assert main() == 1
    assert not any('--remove' in cmd for cmd in calls)


@pytest.mark.parametrize('host_failure', [False, True])
def test_cleanup_only_own_processes_and_tunnel(monkeypatch, tmp_path, host_failure, capsys):
    main, g, calls, _ = launcher(monkeypatch, tmp_path)
    host = Mock(returncode=1 if host_failure else None)
    host.poll.return_value = 1 if host_failure else None
    host.stdout.readline.return_value = b'Porta USB 5901. C\xc3\xb3digo desta sess\xc3\xa3o: 01234567\n'
    dialog = Mock()
    dialog.poll.return_value = 0
    processes = []
    def popen(args, **kwargs):
        processes.append(args)
        return host if len(processes) == 1 else dialog
    monkeypatch.setattr(g['subprocess'], 'Popen', popen)
    selector = Mock()
    selector.__enter__ = Mock(return_value=selector)
    selector.__exit__ = Mock(return_value=False)
    selector.select.return_value = [True]
    monkeypatch.setattr(g['selectors'], 'DefaultSelector', lambda: selector)
    assert main() == (1 if host_failure else 0)
    assert any('--remove' in cmd for cmd in calls)
    assert '--source' in processes[0] and 'evdi' in processes[0]
    assert '--audio' not in processes[0]
    if not host_failure:
        host.terminate.assert_called_once()
        dialog.terminate.assert_not_called()
    else:
        host.terminate.assert_not_called()
        assert len(processes) == 1
    assert '01234567' not in capsys.readouterr().out
    assert not list(tmp_path.rglob('*codigo*'))


def test_help_has_no_session_side_effects(monkeypatch, tmp_path):
    main, g, calls, _ = launcher(monkeypatch, tmp_path)
    monkeypatch.setattr(g['sys'], 'argv', ['segunda-tela-usb', '--help'])
    assert main() == 0
    assert calls == []
    assert not list(tmp_path.iterdir())


def test_install_in_path_with_spaces_and_refuse_overwrite(monkeypatch, tmp_path):
    import shutil
    bundle = tmp_path / 'download with spaces'
    (bundle / 'packaging/usb').mkdir(parents=True)
    for name in ('install.py', 'segunda-tela-usb'):
        shutil.copy2(ROOT / 'packaging/usb' / name, bundle / 'packaging/usb' / name)
    (bundle / 'SOURCE_COMMIT').write_text('a' * 40 + '\n')
    home = tmp_path / 'home with spaces'
    monkeypatch.setenv('HOME', str(home))
    monkeypatch.setenv('XDG_DATA_HOME', str(home / 'custom data'))
    runpy.run_path(str(bundle / 'packaging/usb/install.py'), run_name='__main__')
    binary = home / '.local/bin/segunda-tela-usb'
    assert binary.is_symlink() and binary.resolve().is_file()
    entry = (home / 'custom data/applications/segunda-tela-usb.desktop').read_text()
    assert f'Exec="{binary}"' in entry
    before = binary.resolve()
    with pytest.raises(SystemExit, match='já está instalada'):
        runpy.run_path(str(bundle / 'packaging/usb/install.py'), run_name='__main__')
    assert binary.resolve() == before


def test_existing_custom_launcher_is_not_overwritten(monkeypatch, tmp_path):
    import shutil
    bundle = tmp_path / 'bundle'
    (bundle / 'packaging/usb').mkdir(parents=True)
    shutil.copy2(ROOT / 'packaging/usb/install.py', bundle / 'packaging/usb/install.py')
    (bundle / 'SOURCE_COMMIT').write_text('b' * 40 + '\n')
    home = tmp_path / 'home'
    binary = home / '.local/bin/segunda-tela-usb'
    binary.parent.mkdir(parents=True)
    binary.write_text('custom launcher')
    monkeypatch.setenv('HOME', str(home))
    monkeypatch.setenv('XDG_DATA_HOME', str(home / '.local/share'))
    with pytest.raises(SystemExit, match='Atalho já existe'):
        runpy.run_path(str(bundle / 'packaging/usb/install.py'), run_name='__main__')
    assert binary.read_text() == 'custom launcher'
    assert not (home / '.local/share/segunda-tela-usb').exists()
