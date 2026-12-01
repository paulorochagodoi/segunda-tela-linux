"""No real ADB, display, sockets, host or dialogs: exercise launcher ownership."""
import os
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
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path / 'config'))
    g['_real_choose_mode'] = g['choose_mode']
    from segunda_tela.usb.video_mode import DEFAULT_MODE
    monkeypatch.setitem(g, 'choose_mode', lambda force=False: DEFAULT_MODE)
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


@pytest.mark.parametrize('custom_scale', [None, 1.25])
@pytest.mark.parametrize('host_failure', [False, True])
@pytest.mark.parametrize('selected', ['1920x1200@60', '2160x1856@60', '2880x1800@60'])
def test_cleanup_only_own_processes_and_tunnel(monkeypatch, tmp_path, host_failure, capsys, selected, custom_scale):
    main, g, calls, _ = launcher(monkeypatch, tmp_path)
    monkeypatch.setitem(g, 'choose_mode', lambda force=False: g['parse_mode'](selected))
    if custom_scale is not None:
        g['save_preferences'](g['preferences_path'](), g['Preferences']().select(g['parse_mode'](selected), custom_scale))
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
    assert processes[0][processes[0].index('--mode') + 1] == selected
    assert float(processes[0][processes[0].index('--scale') + 1]) == (g['parse_mode'](selected).default_scale if custom_scale is None else custom_scale)
    assert all('01234567' not in arg for cmd in processes for arg in cmd)
    if not host_failure:
        assert '--text-info' in processes[1] and '--filename=/dev/stdin' in processes[1]
        assert '01234567' in dialog.stdin.write.call_args.args[0]
        dialog.stdin.close.assert_called_once()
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


@pytest.mark.parametrize('active_listener', [False, True])
def test_probe_reuses_time_wait_but_refuses_active_listener(monkeypatch, tmp_path, active_listener):
    main, g, calls, probe = launcher(monkeypatch, tmp_path)
    def bind(_address):
        probe.setsockopt.assert_called_once_with(g['socket'].SOL_SOCKET, g['socket'].SO_REUSEADDR, 1)
        if active_listener:
            raise OSError('LISTEN socket still owns port')
        # Model a TIME_WAIT bind: it succeeds only with the reuse option above.
    probe.bind.side_effect = bind
    original = g['subprocess'].run
    def run(cmd, **kwargs):
        if cmd[0] == 'adb':
            calls.append(cmd)
            raise g['subprocess'].CalledProcessError(1, cmd)
        return original(cmd, **kwargs)
    monkeypatch.setattr(g['subprocess'], 'run', run)
    assert main() == 1
    assert any('get-state' in cmd for cmd in calls) is not active_listener
    assert not any('--remove' in cmd for cmd in calls)


def test_desktop_exec_decodes_special_characters(monkeypatch, tmp_path):
    import shutil
    gi = pytest.importorskip('gi')
    from gi.repository import GLib
    bundle = tmp_path / 'bundle'
    (bundle / 'packaging/usb').mkdir(parents=True)
    shutil.copy2(ROOT / 'packaging/usb/install.py', bundle / 'packaging/usb/install.py')
    (bundle / 'SOURCE_COMMIT').write_text('c' * 40 + '\n')
    home = tmp_path / 'home \\ backslash " quote $ ` %'
    monkeypatch.setenv('HOME', str(home))
    monkeypatch.setenv('XDG_DATA_HOME', str(home / 'custom data'))
    runpy.run_path(str(bundle / 'packaging/usb/install.py'), run_name='__main__')
    keyfile = GLib.KeyFile()
    entry = (home / 'custom data/applications/segunda-tela-usb.desktop').read_text()
    keyfile.load_from_data(entry, len(entry.encode()), GLib.KeyFileFlags.NONE)
    # Desktop Entry string decoding, then Exec field-code/quoted-argument decoding.
    executable = keyfile.get_string('Desktop Entry', 'Exec').replace('%%', '%')
    ok, argv = GLib.shell_parse_argv(executable)
    assert ok and argv == [str(home / '.local/bin/segunda-tela-usb')]
    action = keyfile.get_string('Desktop Action ChooseMode', 'Exec').replace('%%', '%')
    ok, argv = GLib.shell_parse_argv(action)
    assert ok and argv == [str(home / '.local/bin/segunda-tela-usb'), '--choose-mode']


def test_selection_cancel_has_no_adb_host_or_preferences(monkeypatch, tmp_path):
    main, g, calls, _ = launcher(monkeypatch, tmp_path)
    monkeypatch.setitem(g, 'choose_mode', g['_real_choose_mode'])
    def run(cmd, **kwargs):
        calls.append(cmd)
        assert cmd[0] == 'zenity' and '--list' in cmd
        return SimpleNamespace(returncode=1, stdout='')
    monkeypatch.setattr(g['subprocess'], 'run', run)
    assert main() == 0
    assert not g['preferences_path']().exists()
    assert len(calls) == 1


def test_selection_last_mode_reuse_and_force_prompt(monkeypatch, tmp_path):
    _, g, calls, _ = launcher(monkeypatch, tmp_path)
    selected = g['parse_mode']('2160x1856@60')
    g['save_preferences'](g['preferences_path'](), g['Preferences'](selected, True))
    assert g['_real_choose_mode']() == selected
    assert not calls
    def run(cmd, **kwargs):
        calls.append(cmd)
        if '--title=Segunda Tela USB — Escala' in cmd:
            index = cmd.index('1')
            assert cmd[index - 1] == 'TRUE'
            return SimpleNamespace(returncode=0, stdout='1.25\n')
        index = cmd.index(str(selected))
        assert cmd[index - 1] == 'TRUE'
        assert any('experimental' in word.lower() for word in cmd)
        assert '--extra-button=Sempre 2160×1856 60 Hz, escala 200% (salvo), sem perguntar' in cmd
        return SimpleNamespace(returncode=0, stdout='1280x800@60\n')
    monkeypatch.setattr(g['subprocess'], 'run', run)
    assert g['_real_choose_mode'](force=True) == g['parse_mode']('1280x800@60')
    saved, warning = g['load_preferences'](g['preferences_path']())
    assert not saved.skip_prompt and saved.mode == g['parse_mode']('1280x800@60')
    assert saved.scale_for(saved.mode) == 1.25
    assert warning is None


@pytest.mark.parametrize('extra_status', [0, 1, 127])
def test_extra_button_uses_saved_mode_without_prompt_next_time(monkeypatch, tmp_path, extra_status):
    _, g, _, _ = launcher(monkeypatch, tmp_path)
    selected = g['parse_mode']('1920x1080@60')
    g['save_preferences'](g['preferences_path'](), g['Preferences'](selected))
    monkeypatch.setattr(g['subprocess'], 'run', lambda *_, **__: SimpleNamespace(returncode=extra_status, stdout=g['reuse_last_label'](selected)+'\n'))
    assert g['_real_choose_mode']() == selected
    saved, _ = g['load_preferences'](g['preferences_path']())
    assert saved == g['Preferences'](selected, True)


@pytest.mark.parametrize('output,code', [('not-a-mode',0), ('',255)])
def test_bad_selection_does_not_save(monkeypatch, tmp_path, output, code):
    _, g, _, _ = launcher(monkeypatch, tmp_path)
    monkeypatch.setattr(g['subprocess'], 'run', lambda *_, **__: SimpleNamespace(returncode=code, stdout=output))
    with pytest.raises(RuntimeError):
        g['_real_choose_mode']()
    assert not g['preferences_path']().exists()


def test_scale_cancel_preserves_all_preferences_and_never_starts_adb(monkeypatch, tmp_path):
    main, g, calls, _ = launcher(monkeypatch, tmp_path)
    saved = g['Preferences']().select(g['parse_mode']('2160x1856@60'), 1.25)
    g['save_preferences'](g['preferences_path'](), saved)
    before = g['preferences_path']().read_bytes()
    monkeypatch.setitem(g, 'choose_mode', g['_real_choose_mode'])
    def run(cmd, **kwargs):
        calls.append(cmd)
        if '--title=Segunda Tela USB — Escala' in cmd:
            index = cmd.index('1.25')
            assert cmd[index - 1] == 'TRUE'
            return SimpleNamespace(returncode=1, stdout='')
        return SimpleNamespace(returncode=0, stdout='2160x1856@60\n')
    monkeypatch.setattr(g['subprocess'], 'run', run)
    assert main() == 0
    assert len(calls) == 2 and all(cmd[0] == 'zenity' for cmd in calls)
    assert g['preferences_path']().read_bytes() == before


def test_saved_pair_reuse_has_no_scale_dialog(monkeypatch, tmp_path):
    _, g, calls, _ = launcher(monkeypatch, tmp_path)
    mode = g['parse_mode']('2160x1856@60')
    saved = g['Preferences']().select(mode, 1.25)
    g['save_preferences'](g['preferences_path'](), saved)
    label = g['reuse_last_label'](mode, 1.25)
    assert '125%' in label
    monkeypatch.setattr(g['subprocess'], 'run', lambda *_, **__: SimpleNamespace(returncode=0, stdout=label))
    assert g['_real_choose_mode']() == mode
    expected, _ = g['load_preferences'](g['preferences_path']())
    assert expected.skip_prompt and expected.scale_for(mode) == 1.25
    assert g['_real_choose_mode']() == mode


def _paired_store(g, count=2):
    store = g['DeviceStore']()
    ids = [bytes([n + 1]) * 16 for n in range(count)]
    for n, device in enumerate(ids):
        store.add(device, bytes([n + 9]) * 32, now=1_700_000_000 + n)
    return store, ids


def _zenity(monkeypatch, g, answers):
    seen = []
    def run(cmd, **kwargs):
        seen.append(cmd)
        out, code = answers(cmd)
        return SimpleNamespace(returncode=code, stdout=out)
    monkeypatch.setattr(g['subprocess'], 'run', run)
    return seen


def test_forget_one_device_after_confirmation(monkeypatch, tmp_path):
    main, g, _, _ = launcher(monkeypatch, tmp_path)
    store, ids = _paired_store(g)
    monkeypatch.setattr(g['sys'], 'argv', ['segunda-tela-usb', '--forget-devices'])
    seen = _zenity(monkeypatch, g, lambda cmd: (ids[0].hex() + '\n', 0) if '--list' in cmd else ('', 0))
    assert main() == 0
    assert [d.device_id for d in store.list()] == [ids[1].hex()]
    assert any('--question' in cmd for cmd in seen)
    assert all(not any('key' in part for part in cmd) for cmd in seen)
    assert not any(cmd[0] == 'adb' for cmd in seen)


def test_forget_all_and_cancel(monkeypatch, tmp_path):
    main, g, _, _ = launcher(monkeypatch, tmp_path)
    store, ids = _paired_store(g)
    monkeypatch.setattr(g['sys'], 'argv', ['segunda-tela-usb', '--forget-devices'])
    _zenity(monkeypatch, g, lambda cmd: ('Esquecer todos\n', 1) if '--list' in cmd else ('', 1))  # declined
    assert main() == 0 and len(store.list()) == 2
    _zenity(monkeypatch, g, lambda cmd: ('Esquecer todos\n', 1) if '--list' in cmd else ('', 0))
    assert main() == 0 and store.list() == []


def test_forget_with_no_devices_only_informs(monkeypatch, tmp_path):
    main, g, _, _ = launcher(monkeypatch, tmp_path)
    monkeypatch.setattr(g['sys'], 'argv', ['segunda-tela-usb', '--forget-devices'])
    seen = _zenity(monkeypatch, g, lambda cmd: ('', 0))
    assert main() == 0 and len(seen) == 1 and '--info' in seen[0]


def test_dialog_follows_code_rotation_without_putting_code_in_argv(monkeypatch, tmp_path):
    main, g, calls, _ = launcher(monkeypatch, tmp_path)
    _paired_store(g, 1)
    host = Mock(returncode=None)
    host.poll.return_value = None
    lines = iter([b'Porta USB 5901. C\xc3\xb3digo desta sess\xc3\xa3o: 01234567\n',
                  b'Novo c\xc3\xb3digo desta sess\xc3\xa3o: 76543210\n'])
    host.stdout.readline.side_effect = lambda: next(lines, b'')
    first, second = Mock(), Mock()
    first.poll.return_value = None
    second.poll.return_value = 0  # operator closes the refreshed dialog
    dialogs = [first, second]
    processes = []
    def popen(args, **kwargs):
        processes.append(args)
        return host if len(processes) == 1 else dialogs.pop(0)
    monkeypatch.setattr(g['subprocess'], 'Popen', popen)
    selector = Mock()
    selector.__enter__ = Mock(return_value=selector)
    selector.__exit__ = Mock(return_value=False)
    selector.select.return_value = [True]
    monkeypatch.setattr(g['selectors'], 'DefaultSelector', lambda: selector)
    assert main() == 0
    first.terminate.assert_called_once()
    assert '01234567' in first.stdin.write.call_args.args[0] and '76543210' in second.stdin.write.call_args.args[0]
    assert '1 aparelho(s) pareado(s)' in second.stdin.write.call_args.args[0]
    assert all('01234567' not in a and '76543210' not in a for cmd in processes for a in cmd)


def _bundle(tmp_path, name, revision):
    import shutil
    bundle = tmp_path / name
    (bundle / 'packaging/usb').mkdir(parents=True)
    for file in ('install.py', 'segunda-tela-usb'):
        shutil.copy2(ROOT / 'packaging/usb' / file, bundle / 'packaging/usb' / file)
    (bundle / 'SOURCE_COMMIT').write_text(revision + '\n')
    return bundle


def _install(bundle):
    runpy.run_path(str(bundle / 'packaging/usb/install.py'), run_name='__main__')


def _home(monkeypatch, tmp_path):
    home = tmp_path / 'home'
    monkeypatch.setenv('HOME', str(home))
    monkeypatch.setenv('XDG_DATA_HOME', str(home / '.local/share'))
    return home, home / '.local/bin/segunda-tela-usb', home / '.local/share/applications/segunda-tela-usb.desktop'


def test_installer_upgrades_its_own_shortcut_and_keeps_old_revision(monkeypatch, tmp_path):
    home, binary, desktop = _home(monkeypatch, tmp_path)
    _install(_bundle(tmp_path, 'a', 'a' * 40))
    first = binary.resolve()
    _install(_bundle(tmp_path, 'b', 'b' * 40))
    assert binary.resolve() != first and 'b' * 40 in str(binary.resolve())
    assert first.is_file()  # rollback target stays installed
    entry = desktop.read_text()
    assert 'Name=Esquecer aparelhos' in entry and 'X-SegundaTela-Installer=usb' in entry
    assert f'Exec="{binary}" --forget-devices' in entry
    assert not list(binary.parent.glob('.*.new')) and not list(desktop.parent.glob('.*.new'))


def test_installer_upgrades_the_first_release_shortcut_without_marker(monkeypatch, tmp_path):
    home, binary, desktop = _home(monkeypatch, tmp_path)
    old = _bundle(tmp_path, 'old', 'c' * 40)
    _install(old)
    # The v0.5.0 entry had no marker or forget action.
    desktop.write_text('[Desktop Entry]\nType=Application\nName=Segunda Tela USB\n'
                       'Comment=Monitor USB estendido, só imagem\n'
                       f'Exec="{binary}"\nIcon=video-display\nTerminal=false\nCategories=Utility;\nActions=ChooseMode;\n'
                       '\n[Desktop Action ChooseMode]\nName=Escolher resolução\n'
                       f'Exec="{binary}" --choose-mode\n')
    _install(_bundle(tmp_path, 'new', 'd' * 40))
    assert 'd' * 40 in str(binary.resolve()) and 'ForgetDevices' in desktop.read_text()


@pytest.mark.parametrize('foreign', ['binary_elsewhere', 'binary_file', 'desktop_other', 'desktop_symlink', 'binary_in_wrong_dir'])
def test_installer_never_replaces_a_foreign_shortcut(monkeypatch, tmp_path, foreign):
    home, binary, desktop = _home(monkeypatch, tmp_path)
    binary.parent.mkdir(parents=True)
    desktop.parent.mkdir(parents=True)
    other = tmp_path / 'other-launcher'
    other.write_text('mine')
    data = home / '.local/share/segunda-tela-usb'
    if foreign == 'binary_elsewhere':
        binary.symlink_to(other)
    elif foreign == 'binary_file':
        binary.write_text('custom')
    elif foreign == 'binary_in_wrong_dir':  # right name, but not a 40-hex revision directory of ours
        fake = data / 'not-a-revision/packaging/usb'
        fake.mkdir(parents=True)
        (fake / 'segunda-tela-usb').write_text('x')
        binary.symlink_to(fake / 'segunda-tela-usb')
    elif foreign == 'desktop_other':
        desktop.write_text('[Desktop Entry]\nName=Meu atalho\nExec=/bin/true\n')
    else:
        desktop.symlink_to(other)
    before = (os.readlink(binary) if binary.is_symlink() else binary.read_text() if binary.exists() else None,
              os.readlink(desktop) if desktop.is_symlink() else desktop.read_text() if desktop.exists() else None)
    with pytest.raises(SystemExit, match='Atalho já existe'):
        _install(_bundle(tmp_path, 'n', 'e' * 40))
    after = (os.readlink(binary) if binary.is_symlink() else binary.read_text() if binary.exists() else None,
             os.readlink(desktop) if desktop.is_symlink() else desktop.read_text() if desktop.exists() else None)
    assert before == after
    assert not (data / ('e' * 40)).exists()  # refused before copying anything


@pytest.mark.parametrize('marked', [False, True])
def test_installer_keeps_a_user_edited_desktop_entry(monkeypatch, tmp_path, marked):
    home, binary, desktop = _home(monkeypatch, tmp_path)
    _install(_bundle(tmp_path, 'a', 'a' * 40))
    text = desktop.read_text().replace('Icon=video-display', 'Icon=meu-icone')
    if not marked:
        text = text.replace('X-SegundaTela-Installer=usb\n', '')
    desktop.write_text(text)
    with pytest.raises(SystemExit, match='Atalho já existe'):
        _install(_bundle(tmp_path, 'b', 'b' * 40))
    assert desktop.read_text() == text and 'a' * 40 in str(binary.resolve())
