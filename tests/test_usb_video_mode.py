import argparse
import socket
from types import SimpleNamespace

import pytest

from segunda_tela.display.edid import build_edid, edid_checksum_ok, parse_edid
from segunda_tela.usb import h264
from segunda_tela.usb.video_mode import DEFAULT_MODE, MODES, VideoMode, parse_mode


@pytest.mark.parametrize('mode', MODES)
def test_mode_wire_caps_level_edid_and_refresh(mode):
    assert parse_mode(str(mode)) is mode
    caps = h264.pipeline_description('synthetic', 2, False, mode)
    assert f'width={mode.width},height={mode.height},framerate={mode.fps}/1' in caps
    assert f'level=(string){mode.encoder_levels}' in caps
    edid = build_edid([mode.timing])
    assert edid_checksum_ok(edid)
    assert parse_edid(edid).modes == [mode.timing]
    assert h264.mode_matches((mode.width, mode.height, 59), mode)
    assert h264.mode_matches((mode.width, mode.height, 60), mode)
    assert not h264.mode_matches((mode.width, mode.height, 58), mode)
    assert not h264.mode_matches((mode.height, mode.width, 60), mode)
    assert mode.frame_bytes == mode.width * mode.height * 4
    peer = SimpleNamespace(settimeout=lambda _: None, recv=lambda _: b'12345678', sendall=lambda data: sent.append(data))
    sent = []
    h264.authenticate(peer, b'12345678', mode)
    assert h264.HELLO.unpack(sent[0]) == (b'STH1', *mode.timing)


@pytest.mark.parametrize('text', ['1920x1200@59', '1920x1200@0', '3840x2160@60', '2160x1856@120', '1920x1200', '1920X1200@60', '1920x1200@60 ! fakesink', ''])
def test_parse_rejects_unknown_or_malformed_modes(text):
    with pytest.raises(argparse.ArgumentTypeError, match='inválido'):
        parse_mode(text)


def test_level_table_and_constructor_validation():
    assert [(str(m), m.level_idc) for m in MODES] == [
        ('1920x1200@60', 50), ('1920x1080@60', 42), ('2560x1600@60', 51),
        ('1280x800@60', 41), ('2160x1856@60', 51), ('1080x928@60', 41), ('2880x1800@60', 52)]
    with pytest.raises(ValueError, match='não suportado'):
        VideoMode(3840, 2160)
    with pytest.raises(ValueError, match='não suportado'):
        VideoMode(1920.0, 1200)
    assert str(DEFAULT_MODE) == '1920x1200@60'


def au(level, profile=100):
    return b'\0\0\0\1' + bytes((0x67, profile, 0, level)) + b'\0\0\1\x68\x00'


@pytest.mark.parametrize('mode', MODES)
def test_sps_and_local_reader_require_exact_mode_level(mode):
    h264.validate_parameter_sets(au(mode.level_idc), mode)
    for wrong in (41, 42, 50, 51, 52):
        if wrong == mode.level_idc:
            continue
        with pytest.raises(ValueError, match='SPS precisa'):
            h264.validate_parameter_sets(au(wrong), mode)
    with pytest.raises(ValueError, match='SPS precisa'):
        h264.validate_parameter_sets(au(mode.level_idc, profile=66), mode)
    with pytest.raises(ValueError, match='PPS ausente'):
        h264.validate_parameter_sets(b'\0\0\1' + bytes((0x67, 100, 0, mode.level_idc)), mode)
    h264.validate_parameter_sets(b'\0\0\1\x41\x00', mode, required=False)
    with pytest.raises(ValueError, match='SPS precisa'):
        h264.validate_parameter_sets(au(10), mode, required=False)
    host, peer = socket.socketpair()
    payload = au(mode.level_idc)
    with host, peer:
        host.sendall(h264.HELLO.pack(b'STH1', *mode.timing))
        host.sendall(h264.PACKET.pack(len(payload), 1, 0) + payload)
        host.sendall(h264.PACKET.pack(0, 2, 0))
        assert h264.drain_local(peer, b'12345678', mode) == 1


@pytest.mark.parametrize('mode', MODES)
def test_selected_edid_and_cosmic_commands_only_use_selected_mode(mode, monkeypatch):
    from segunda_tela.display import virtual, randr
    created = []
    monkeypatch.setattr(virtual, 'create_virtual_display', lambda *args, **kwargs: created.append((args, kwargs)))
    h264.create_evdi_display(mode)
    args, kwargs = created[0]
    assert args == (mode.width, mode.height)
    assert kwargs['modes'] == [mode.timing] and kwargs['fps'] == mode.fps
    commands = []
    monkeypatch.setattr(randr, 'query_layout', lambda **_: SimpleNamespace(outputs=[]))
    monkeypatch.setattr(h264.subprocess, 'run', lambda cmd, **_: commands.append(cmd))
    h264.force_evdi_desktop_mode('DVI-I-4', mode)
    assert commands[0] == ['cosmic-randr', 'mode', 'DVI-I-4', str(mode.width), str(mode.height), '--refresh', '60', '--scale', '1.0']


def test_wrong_hello_fails_cleanly():
    host, peer = socket.socketpair()
    with host, peer:
        host.sendall(h264.HELLO.pack(b'STH1', 1920, 1080, 60))
        with pytest.raises(ValueError, match='HELLO'):
            h264.drain_local(peer, b'12345678')


@pytest.mark.parametrize('mode', MODES)
def test_evdi_capture_uses_selected_frame_size_and_caps(mode):
    import threading
    from queue import SimpleQueue
    stop = threading.Event()
    counts = {'evdi_skipped': 0, 'evdi_submitted': 0}
    caps = []
    released = []
    monitor = SimpleNamespace(mode=(mode.width, mode.height, 59),
        wait_frame_damage=lambda *_: (1, memoryview(bytes(mode.frame_bytes)), []),
        release_frame=lambda: released.append(True))
    def push(name, buf):
        assert name == 'push-buffer'
        assert len(buf.data) == mode.frame_bytes
        assert buf.duration == 1_000_000_000 // mode.fps
        stop.set()
        return 0
    gst = SimpleNamespace(SECOND=1_000_000_000, FlowReturn=SimpleNamespace(OK=0),
        Caps=SimpleNamespace(from_string=lambda text: caps.append(text) or text),
        Buffer=SimpleNamespace(new_wrapped=lambda data: SimpleNamespace(data=data)))
    app = SimpleNamespace(set_property=lambda *_: None, emit=push)
    h264.feed_evdi(gst, app, monitor, stop, counts, SimpleQueue(), 1, mode)
    assert counts == {'evdi_skipped': 0, 'evdi_submitted': 1}
    assert released == [True]
    assert f'width={mode.width},height={mode.height}' in caps[0]


@pytest.mark.parametrize('selected', [None, '2160x1856@60'])
def test_cli_passes_selected_or_default_mode_to_all_local_stages(monkeypatch, selected):
    import contextlib
    calls = []
    mode = DEFAULT_MODE if selected is None else parse_mode(selected)
    args = ['usb-h264'] + ([] if selected is None else ['--mode', selected])
    monkeypatch.setattr(h264.argparse._sys, 'argv', args)
    monkeypatch.setattr(h264.signal, 'signal', lambda *_: None)
    class Endpoint:
        def __enter__(self): return self
        def __exit__(self, *_): pass
    endpoints = (Endpoint(), Endpoint())
    monkeypatch.setattr(h264.socket, 'socketpair', lambda: endpoints)
    class Pool:
        def __enter__(self): return self
        def __exit__(self, *_): pass
        def submit(self, func, *params):
            calls.append(('reader', params[-1]))
            return SimpleNamespace(result=lambda: 2)
    monkeypatch.setattr(h264, 'ThreadPoolExecutor', lambda **_: Pool())
    monkeypatch.setattr(h264, 'optional_audio', lambda *_, **__: contextlib.nullcontext(None))
    monkeypatch.setattr(h264, 'authenticate', lambda conn, token, selected: calls.append(('auth', selected)))
    monkeypatch.setattr(h264, 'encode', lambda *_, **kwargs: calls.append(('encode', kwargs['mode'])))
    assert h264.main() == 0
    assert calls == [('reader', mode), ('auth', mode), ('encode', mode)]


@pytest.mark.parametrize('mode', MODES)
def test_only_high_40_to_41_can_be_promoted_before_wire(mode):
    if mode.level_idc == 41:
        assert h264.wire_parameter_sets(au(40), mode, required=True) == au(41)
        assert h264.wire_parameter_sets(au(41), mode, required=True) == au(41)
    else:
        with pytest.raises(ValueError, match='SPS precisa'):
            h264.wire_parameter_sets(au(40), mode, required=True)
    if mode.level_idc == 52:
        assert h264.wire_parameter_sets(au(52), mode, required=True) == au(52)
    else:
        with pytest.raises(ValueError, match='SPS precisa'):
            h264.wire_parameter_sets(au(52), mode, required=True)
    with pytest.raises(ValueError, match='SPS precisa'):
        h264.wire_parameter_sets(au(40, profile=66), mode, required=True)


@pytest.mark.parametrize('mode', MODES)
def test_va_memory_and_only_synthetic_source_needs_extra_queue(mode):
    synthetic = h264.pipeline_description('synthetic', 60, True, mode)
    evdi = h264.pipeline_description('evdi', 0, False, mode)
    for pipeline in (synthetic, evdi):
        assert 'vapostproc ! video/x-raw(memory:VAMemory),format=NV12 ! vah264enc' in pipeline
    assert synthetic.count('queue max-size-buffers=2 max-size-bytes=0 max-size-time=0') == 1
    assert 'queue max-size-buffers' not in evdi
    assert 'appsrc name=capture' in evdi and 'max-buffers=2 max-bytes=0' in evdi


def test_native_tab_s10_fe_plus_requires_level_52_macroblock_budget():
    mode = parse_mode('2880x1800@60')
    blocks = ((mode.width + 15) // 16) * ((mode.height + 15) // 16)
    assert blocks == 20340
    assert blocks * mode.fps == 1220400
    assert blocks <= 36864  # Both 5.1 and 5.2 MaxFS (ITU-T H.264 Table A-1).
    assert 983040 < blocks * mode.fps <= 2073600  # 5.1 < demand <= 5.2 MaxMBPS.
    assert mode.level_idc == 52
    with pytest.raises(ValueError, match='SPS precisa'):
        h264.wire_parameter_sets(au(51), mode, required=True)


def test_evdi_scale_nudge_preserves_panel_position_and_scale(monkeypatch):
    from segunda_tela.display import randr
    panel = randr.Output('eDP-1', x=300, y=200, width=1920, height=1200, scale=1.5)
    monkeypatch.setattr(randr, 'query_layout', lambda **_: randr.Layout('cosmic-randr', [panel]))
    commands = []
    monkeypatch.setattr(h264.subprocess, 'run', lambda cmd, **_: commands.append(cmd))
    h264.force_evdi_desktop_mode('DVI-I-4')
    assert commands == [
        ['cosmic-randr', 'mode', 'DVI-I-4', '1920', '1200', '--refresh', '60', '--scale', '1.0'],
        ['cosmic-randr', 'position', 'DVI-I-4', '1580', '200'],
    ]
    assert (panel.x, panel.y, panel.scale) == (300, 200, 1.5)


def test_default_scales_and_closed_cli_values():
    from segunda_tela.usb.video_mode import parse_scale
    assert [(str(m), m.default_scale) for m in MODES] == [
        ('1920x1200@60', 1.0), ('1920x1080@60', 1.0), ('2560x1600@60', 1.5),
        ('1280x800@60', 1.0), ('2160x1856@60', 2.0), ('1080x928@60', 1.0), ('2880x1800@60', 1.5)]
    assert [parse_scale(s) for s in ('1', '1.0', '1.25', '1.5', '2', '2.0')] == [1, 1, 1.25, 1.5, 2, 2]
    for invalid in ('0', '1.1', '100', 'nan', 'inf', '1; cmd'):
        with pytest.raises(argparse.ArgumentTypeError):
            parse_scale(invalid)


@pytest.mark.parametrize('scale', [1.0, 1.25, 1.5, 2.0])
def test_evdi_selected_scale_is_applied_without_panel_changes(scale, monkeypatch):
    from segunda_tela.display import randr
    monkeypatch.setattr(randr, 'query_layout', lambda **_: randr.Layout('cosmic-randr', []))
    commands = []
    monkeypatch.setattr(h264.subprocess, 'run', lambda cmd, **_: commands.append(cmd))
    h264.force_evdi_desktop_mode('DVI-I-4', scale=scale)
    assert commands[0][-2:] == ['--scale', str(scale)]
    assert all(cmd[2] == 'DVI-I-4' for cmd in commands)
