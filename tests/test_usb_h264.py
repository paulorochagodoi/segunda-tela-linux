import socket
import threading
from queue import SimpleQueue
from types import SimpleNamespace

import pytest

from segunda_tela.usb import h264


def test_usb_h264_rejects_invalid_token_without_revealing_stream():
    host, peer = socket.socketpair()
    with host, peer:
        peer.sendall(b"e" * h264.TOKEN_BYTES)
        with pytest.raises(ValueError, match="token USB"):
            h264.authenticate(host, b"f" * h264.TOKEN_BYTES)
        host.shutdown(socket.SHUT_WR)
        assert peer.recv(1) == b""


def test_usb_h264_rejects_truncated_frame():
    host, peer = socket.socketpair()
    token = b"f" * h264.TOKEN_BYTES
    with host, peer:
        host.sendall(h264.HELLO.pack(b"STH1", h264.WIDTH, h264.HEIGHT, h264.FPS))
        host.sendall(h264.PACKET.pack(20, 1, 0) + b"short")
        host.shutdown(socket.SHUT_WR)
        with pytest.raises(EOFError, match="incompleto"):
            h264.drain_local(peer, token)
        assert h264.read_exact(host, h264.TOKEN_BYTES) == token


@pytest.mark.parametrize(("level", "end_sequence", "error"), [
    (42, 2, None),
    (42, 3, "sequência"),
    (40, 2, "High 4.2"),
])
def test_usb_h264_reader_checks_profile_level_and_packet_sequence(level, end_sequence, error):
    start = b"\0\0\0\1"
    frame = start + bytes((0x67, 100, 0, level)) + start + b"\x68\x00"
    token = b"a" * h264.TOKEN_BYTES
    host, peer = socket.socketpair()
    with host, peer:
        host.sendall(h264.HELLO.pack(b"STH1", h264.WIDTH, h264.HEIGHT, h264.FPS))
        host.sendall(h264.PACKET.pack(len(frame), 1, 0) + frame)
        host.sendall(h264.PACKET.pack(0, end_sequence, 0))
        if error is None:
            assert h264.drain_local(peer, token) == 1
        else:
            with pytest.raises(ValueError, match=error):
                h264.drain_local(peer, token)


def test_usb_h264_capture_does_not_repeat_previous_evdi_publication():
    events = iter((1, 1, 3))
    frame = memoryview(bytes(h264.WIDTH * h264.HEIGHT * 4))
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
        mode=(h264.WIDTH, h264.HEIGHT, h264.FPS),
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
    h264.feed_evdi(gst, appsrc, monitor, stop, counts, captured)
    assert counts == {"evdi_skipped": 1, "evdi_submitted": 2}
    assert len(released) == 3
    assert len(pushed) == captured.qsize() == 2
