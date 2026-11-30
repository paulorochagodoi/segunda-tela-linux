import socket
import struct
from concurrent.futures import ThreadPoolExecutor

import pytest

from segunda_tela.usb import wayland_guard as guard


def event(target, opcode, payload):
    return struct.pack("=II", target, ((8 + len(payload)) << 16) | opcode) + payload


def receive(peer):
    target, size_opcode = struct.unpack("=II", peer.recv(8, socket.MSG_WAITALL))
    payload = peer.recv((size_opcode >> 16) - 8, socket.MSG_WAITALL)
    return target, size_opcode & 65535, payload


def global_event(name, interface):
    length = len(interface) + 1
    payload = struct.pack("=II", name, length) + interface + bytes(1 + (-length % 4)) + struct.pack("=I", 1)
    return event(2, 0, payload)


def serve(peer, layout_events):
    request = receive(peer)
    assert request == (1, 1, struct.pack("=I", 2))
    for messages in (
        global_event(31, guard.WLR_MANAGER) + global_event(32, guard.COSMIC_MANAGER),
        None,
        b"",
        b"",
        b"",
        layout_events,
    ):
        if messages is None:
            target, opcode, payload = receive(peer)
            assert (target, opcode) == (2, 0)
            assert struct.unpack_from("=I", payload)[0] == 31
            assert guard.WLR_MANAGER + b"\0" in payload
            manager, = struct.unpack_from("=I", payload, len(payload) - 4)
            messages = event(manager, 1, struct.pack("=I", 7))
        target, opcode, payload = receive(peer)
        assert (target, opcode) == (1, 0)
        callback, = struct.unpack("=I", payload)
        peer.sendall(messages + event(callback, 0, struct.pack("=I", 0)))


def test_layout_changes_between_roundtrips_invalidate_queued_capture_even_after_revert():
    # Mirror and restore before the client reads either update. Wayland's
    # serial still advances twice even though the final geometry is identical.
    # Also deliver the updates after the first sync callback, reproducing
    # COSMIC queuing the serial change from an idle task.
    serials = event(4, 1, struct.pack("=I", 8)) + event(4, 1, struct.pack("=I", 9))
    conn, peer = socket.socketpair()
    with conn, peer, ThreadPoolExecutor(max_workers=1) as pool:
        peer.settimeout(1)
        remote = pool.submit(serve, peer, serials)
        watcher = guard.OutputGeneration(conn)
        watcher.subscribe()
        assert watcher.serial == 7
        watcher.confirm(7)
        with pytest.raises(guard.LayoutChanged, match="layout mudou"):
            watcher.confirm(7)
        assert watcher.serial == 9
        # A caller cannot reset the trust boundary using the current serial.
        with pytest.raises(guard.LayoutChanged):
            watcher.confirm(9)
        remote.result(timeout=1)


def test_disconnect_from_compositor_invalidates_guard_permanently():
    conn, peer = socket.socketpair()
    with conn, peer:
        watcher = guard.OutputGeneration(conn)
        watcher.serial = 7
        peer.close()
        with pytest.raises(guard.LayoutChanged):
            watcher.confirm(7)
        assert watcher.stale
