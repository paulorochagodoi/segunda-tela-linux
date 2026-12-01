import socket
import threading
from queue import SimpleQueue
from types import SimpleNamespace

import pytest

from segunda_tela.usb import h264


def test_usb_h264_session_token_is_eight_ascii_digits_with_leading_zeros(monkeypatch):
    monkeypatch.setattr(h264.secrets, "randbelow", lambda _n: 42)
    token = h264.session_token()
    assert token == b"00000042"
    assert len(token) == h264.TOKEN_BYTES == 8
    assert token.decode("ascii").isdigit()


def test_usb_h264_rejects_invalid_token_without_revealing_stream():
    host, peer = socket.socketpair()
    with host, peer:
        peer.sendall(b"11111111")
        with pytest.raises(ValueError, match="token USB"):
            h264.authenticate(host, b"22222222")
        host.shutdown(socket.SHUT_WR)
        assert peer.recv(1) == b""


def test_usb_h264_rejects_truncated_frame():
    host, peer = socket.socketpair()
    token = b"33333333"
    with host, peer:
        host.sendall(h264.HELLO.pack(b"STH1", h264.DEFAULT_MODE.width, h264.DEFAULT_MODE.height, h264.DEFAULT_MODE.fps))
        host.sendall(h264.PACKET.pack(20, 1, 0) + b"short")
        host.shutdown(socket.SHUT_WR)
        with pytest.raises(EOFError, match="incompleto"):
            h264.drain_local(peer, token)
        assert h264.read_exact(host, h264.TOKEN_BYTES) == token


@pytest.mark.parametrize(("level", "end_sequence", "error"), [
    (50, 2, None),
    (50, 3, "sequência"),
    (42, 2, "High 5.0"),
])
def test_usb_h264_reader_checks_profile_level_and_packet_sequence(level, end_sequence, error):
    start = b"\0\0\0\1"
    frame = start + bytes((0x67, 100, 0, level)) + start + b"\x68\x00"
    token = b"44444444"
    host, peer = socket.socketpair()
    with host, peer:
        host.sendall(h264.HELLO.pack(b"STH1", h264.DEFAULT_MODE.width, h264.DEFAULT_MODE.height, h264.DEFAULT_MODE.fps))
        host.sendall(h264.PACKET.pack(len(frame), 1, 0) + frame)
        host.sendall(h264.PACKET.pack(0, end_sequence, 0))
        if error is None:
            assert h264.drain_local(peer, token) == 1
        else:
            with pytest.raises(ValueError, match=error):
                h264.drain_local(peer, token)


def test_usb_h264_mode_matches_accepts_truncated_59hz():
    assert h264.mode_matches((1920, 1200, 60))
    assert h264.mode_matches((1920, 1200, 59))
    assert not h264.mode_matches((1920, 1080, 60))
    assert not h264.mode_matches(None)


def test_usb_h264_capture_does_not_repeat_previous_evdi_publication():
    events = iter((1, 1, 3))
    frame = memoryview(bytes(h264.DEFAULT_MODE.width * h264.DEFAULT_MODE.height * 4))
    stop = threading.Event()
    released = []
    pushed = []
    captured = SimpleQueue()
    counts = {"evdi_skipped": 0, "evdi_submitted": 0}
    gst = SimpleNamespace(
        Caps=SimpleNamespace(from_string=lambda caps: caps),
        Buffer=SimpleNamespace(new_wrapped=lambda data: SimpleNamespace(data=data)),
        FlowReturn=SimpleNamespace(OK=0),
        SECOND=1_000_000_000,
    )
    monitor = SimpleNamespace(
        mode=(h264.DEFAULT_MODE.width, h264.DEFAULT_MODE.height, 59),
        wait_frame_damage=lambda _seq, _timeout: (next(events), frame, []),
        release_frame=lambda: released.append(True),
    )

    def push(name, buffer):
        assert name == "push-buffer"
        pushed.append(buffer)
        if len(pushed) == 2:
            stop.set()
        return gst.FlowReturn.OK

    appsrc = SimpleNamespace(set_property=lambda *_: None, emit=push)
    h264.feed_evdi(gst, appsrc, monitor, stop, counts, captured, 17)
    assert counts == {"evdi_skipped": 1, "evdi_submitted": 2}
    assert len(released) == 3
    assert len(pushed) == captured.qsize() == 2
    assert [captured.get()[1], captured.get()[1]] == [17, 17]


def test_usb_h264_authentication_deadline_covers_partial_reads(monkeypatch):
    clock = iter((10.0, 10.0, 14.9, 15.1))
    monkeypatch.setattr(h264.time, "monotonic", lambda: next(clock))
    timeouts = []
    peer = SimpleNamespace(settimeout=timeouts.append, recv=lambda _size: b"0")
    with pytest.raises(TimeoutError, match="prazo de autenticação"):
        h264.authenticate(peer, b"00000000")
    assert timeouts == pytest.approx([5.0, 0.1])


def test_usb_h264_reports_receiver_eof_without_an_encoded_frame():
    host, peer = socket.socketpair()
    with host, peer:
        h264.require_receiver(host)
        peer.close()
        with pytest.raises(ConnectionError, match="receptor encerrou"):
            h264.require_receiver(host)


def test_usb_h264_layout_rejects_mirror_unknown_geometry_and_other_edid(tmp_path):
    from segunda_tela.display.randr import Layout, Output

    connector = tmp_path / "card7-DVI-I-2"
    connector.mkdir()
    (connector / "edid").write_bytes(b"edid desta sessao")
    panel = Output("eDP-1", x=0, y=0, width=1920, height=1200)
    target = Output("DVI-I-2", x=1920, y=0, width=1920, height=1200)
    other_evdi = Output("DVI-I-1", x=3840, y=0, width=1920, height=1200)
    layout = Layout("cosmic-randr", [panel, target, other_evdi])

    assert h264.extended_output(connector, b"edid desta sessao", layout)
    target.scale = 1.5
    assert not h264.extended_output(connector, b"edid desta sessao", layout)
    assert h264.extended_output(connector, b"edid desta sessao", layout, scale=1.5)
    target.scale = 1.0
    assert h264.extended_output(connector, b"edid desta sessao", layout)
    assert not h264.extended_output(connector, b"outro edid", layout)
    target.mirroring = panel.name
    assert not h264.extended_output(connector, b"edid desta sessao", layout)
    target.mirroring = None
    target.x = 0
    assert not h264.extended_output(connector, b"edid desta sessao", layout)
    target.x = None
    assert not h264.extended_output(connector, b"edid desta sessao", layout)
    layout.outputs.remove(target)
    assert not h264.extended_output(connector, b"edid desta sessao", layout)


def test_usb_h264_wait_binds_the_open_card_with_exact_edid(tmp_path, monkeypatch):
    edid = b"edid desta sessao"
    for name, data in (("card8-DVI-I-2", edid), ("card7-DVI-I-1", b"wrong"), ("card7-DVI-I-3", edid)):
        path = tmp_path / name
        path.mkdir()
        (path / "edid").write_bytes(data)
    checked = []
    monkeypatch.setattr(h264, "query_extended_output", lambda path, _edid, **_: checked.append(path) or True)
    monitor = SimpleNamespace(card=7, edid=edid, mode=(1920, 1200, 60))
    host, peer = socket.socketpair()
    with host, peer:
        assert h264.wait_for_extended_mode(monitor, host, tmp_path) == tmp_path / "card7-DVI-I-3"
    assert checked == [tmp_path / "card7-DVI-I-3"]


def test_usb_h264_wait_corrects_restored_scale_even_when_mode_matches(tmp_path, monkeypatch):
    edid = b'owned output'
    connector = tmp_path / 'card7-DVI-I-3'
    connector.mkdir()
    (connector / 'edid').write_bytes(edid)
    corrected = []
    monkeypatch.setattr(h264, 'query_extended_output', lambda *_, **__: bool(corrected))
    monkeypatch.setattr(h264, 'force_evdi_desktop_mode', lambda name, mode, **_: corrected.append((name, mode)))
    monkeypatch.setattr(h264.time, 'sleep', lambda _: None)
    monitor = SimpleNamespace(card=7, edid=edid, mode=(1920, 1200, 60))
    host, peer = socket.socketpair()
    with host, peer:
        assert h264.wait_for_extended_mode(monitor, host, tmp_path) == connector
    assert corrected == [('DVI-I-3', h264.DEFAULT_MODE)]
