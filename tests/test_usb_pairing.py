import os
from pathlib import Path
import socket
import threading

import pytest

from segunda_tela.usb import pairing
from segunda_tela.usb.h264 import read_exact

HELLO = b"STH1" + bytes(6)
VECTORS = Path(__file__).parent / "vectors" / "usb-pairing-v1.properties"
ZERO_ID = bytes(16)


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def store(tmp_path):
    return pairing.DeviceStore(tmp_path / "cfg" / "segunda-tela" / "devices")


@pytest.fixture
def codes():
    seen = []
    book = pairing.CodeBook(seen.append, clock=Clock())
    book.seen = seen
    return book


def run_host(codes, store, client, timeout=2.0):
    """Run host_handshake against `client(sock)`; return (auth or exception, client result)."""
    host, peer = socket.socketpair()
    outcome = {}

    def serve():
        with host:
            try:
                outcome["host"] = pairing.host_handshake(host, codes, store, HELLO, read_exact, timeout=timeout)
            except Exception as exc:  # the test inspects the type
                outcome["host"] = exc

    thread = threading.Thread(target=serve)
    thread.start()
    with peer:
        peer.settimeout(3)
        try:
            outcome["client"] = client(peer)
        except Exception as exc:
            outcome["client"] = exc
    thread.join(5)
    return outcome["host"], outcome["client"]


def recv(sock, size):
    return read_exact(sock, size)


def client_enroll(code, previous=ZERO_ID, *, fixed_nc=None, tamper_ack=False):
    def run(sock):
        nc = fixed_nc or os.urandom(16)
        sock.sendall(pairing.header(pairing.OP_ENROLL) + nc + previous)
        nh = recv(sock, 16)
        sock.sendall(pairing.enroll_client_proof(code, nc, nh, previous))
        blob = recv(sock, 16 + 32 + 32)
        device_id, wrap, tag = blob[:16], blob[16:48], blob[48:]
        assert tag == pairing.enroll_host_tag(code, nc, nh, device_id, wrap)
        pad = pairing.mac(code, pairing.L_WRAP, nc, nh, device_id)
        key = bytes(a ^ b for a, b in zip(wrap, pad))
        ack = pairing.ack_tag(key, device_id, nc, nh)
        sock.sendall(bytes(32) if tamper_ack else ack)
        assert recv(sock, len(HELLO)) == HELLO
        return device_id, key, pairing.session_token(key, nc, nh)
    return run


def client_auth(device_id, key, *, nc=None, replay_proof=None):
    def run(sock):
        n = nc or os.urandom(16)
        sock.sendall(pairing.header(pairing.OP_AUTH) + device_id + n)
        status = recv(sock, 1)
        if status != pairing.ACCEPT:
            return status
        nh = recv(sock, 16)
        sock.sendall(replay_proof or pairing.auth_client_proof(key, device_id, n, nh))
        proof = recv(sock, 32)
        assert proof == pairing.auth_host_proof(key, device_id, n, nh)
        assert recv(sock, len(HELLO)) == HELLO
        return pairing.session_token(key, n, nh)
    return run


def enroll(codes, store, **kw):
    auth, client = run_host(codes, store, client_enroll(codes.code, **kw))
    assert isinstance(auth, pairing.Authenticated), (auth, client)
    return auth, client


def test_enroll_then_authenticate_without_code(codes, store):
    auth, (device_id, key, token) = enroll(codes, store)
    assert auth.kind == "enroll" and auth.device_id == device_id and auth.token == token
    path = store.directory / f"{device_id.hex()}.json"
    assert path.stat().st_mode & 0o777 == 0o600 and store.directory.stat().st_mode & 0o777 == 0o700
    assert str(codes.code, "ascii") not in path.read_text()
    auth2, token2 = run_host(codes, store, client_auth(device_id, key))
    assert auth2.kind == "paired" and auth2.token == token2 and len(token2) == 32
    assert token2 != token  # fresh nonces: a new session secret each time


def test_code_is_single_use(codes, store):
    code = codes.code
    enroll(codes, store)
    auth, _ = run_host(codes, store, client_enroll(code))
    assert isinstance(auth, ValueError)
    legacy, _ = run_host(codes, store, lambda s: s.sendall(code))
    assert isinstance(legacy, ValueError)


def test_legacy_code_flow_still_works(codes, store):
    def legacy(sock):
        sock.sendall(codes.code)
        return recv(sock, len(HELLO))
    auth, hello = run_host(codes, store, legacy)
    assert auth.kind == "legacy" and auth.token == codes.code and hello == HELLO
    assert store.list() == []


def test_wrong_key_is_refused_and_leaks_nothing(codes, store):
    _, (device_id, key, _) = enroll(codes, store)
    auth, client = run_host(codes, store, client_auth(device_id, os.urandom(32)))
    assert isinstance(auth, ValueError) and isinstance(client, (EOFError, ConnectionError, OSError))


def test_recorded_proof_cannot_be_replayed(codes, store):
    _, (device_id, key, _) = enroll(codes, store)
    nc = os.urandom(16)
    captured = {}

    def record(sock):
        sock.sendall(pairing.header(pairing.OP_AUTH) + device_id + nc)
        assert recv(sock, 1) == pairing.ACCEPT
        nh = recv(sock, 16)
        captured["proof"] = pairing.auth_client_proof(key, device_id, nc, nh)
        sock.sendall(captured["proof"])
        recv(sock, 32 + len(HELLO))

    run_host(codes, store, record)
    auth, _ = run_host(codes, store, client_auth(device_id, key, nc=nc, replay_proof=captured["proof"]))
    assert isinstance(auth, ValueError)  # new nh, same nc and recorded proof


def test_forgotten_or_unknown_device_gets_single_reject_byte(codes, store):
    _, (device_id, key, _) = enroll(codes, store)
    assert store.forget(device_id.hex()) == 1
    auth, client = run_host(codes, store, client_auth(device_id, key))
    assert isinstance(auth, ValueError) and client == pairing.REJECT
    auth, client = run_host(codes, store, client_auth(os.urandom(16), key))
    assert client == pairing.REJECT


def test_three_wrong_code_proofs_rotate_the_code(codes, store):
    first = codes.code
    for attempt in range(3):
        auth, _ = run_host(codes, store, client_enroll(b"00000000" if first != b"00000000" else b"11111111"))
        assert isinstance(auth, ValueError)
    assert codes.code != first and codes.seen == [codes.code] and codes.rotations == 1
    auth, _ = run_host(codes, store, client_enroll(first))  # the old code is dead
    assert isinstance(auth, ValueError)
    enroll(codes, store)  # the new one works


def test_wrong_legacy_codes_also_count(codes, store):
    first = codes.code
    bad = b"00000000" if first != b"00000000" else b"11111111"
    for _ in range(3):
        run_host(codes, store, lambda s: s.sendall(bad))
    assert codes.code != first


def test_code_expires_after_five_minutes(store):
    clock = Clock()
    seen = []
    book = pairing.CodeBook(seen.append, clock=clock)
    old = book.code
    clock.now += pairing.CODE_TTL - 1
    book.tick()
    assert book.code == old
    clock.now += 2
    book.tick()
    assert book.code != old and seen == [book.code]
    # an expired code seen mid-handshake still gets nh, then is refused
    clock.now += pairing.CODE_TTL + 1
    auth, client = run_host(book, store, client_enroll(old))
    assert isinstance(auth, ValueError) and isinstance(client, (EOFError, OSError, ConnectionError))


def test_enroll_always_answers_nh_even_when_code_is_spent(codes, store):
    code = codes.code
    enroll(codes, store)
    got = {}

    def probe(sock):
        sock.sendall(pairing.header(pairing.OP_ENROLL) + os.urandom(16) + ZERO_ID)
        got["nh"] = recv(sock, 16)
    run_host(codes, store, probe, timeout=0.5)
    assert len(got["nh"]) == 16


def test_bad_ack_is_not_stored(codes, store):
    auth, client = run_host(codes, store, client_enroll(codes.code, tamper_ack=True))
    assert isinstance(auth, ValueError) and store.list() == []
    assert codes.current() is not None  # the code was not spent


@pytest.mark.parametrize("raw", [b"", b"STP1", b"STP1\x03\0\0\0", b"STP1\x01\x01\0\0", b"abcdefgh", b"1234567x", b"STP2\x01\0\0\0"])
def test_malformed_headers_are_refused(codes, store, raw):
    auth, _ = run_host(codes, store, lambda s: s.sendall(raw), timeout=0.3)
    assert isinstance(auth, Exception)


def test_stalled_client_hits_the_deadline(codes, store):
    stop = threading.Event()
    auth, _ = run_host(codes, store, lambda s: stop.wait(1.0), timeout=0.3)
    assert isinstance(auth, (TimeoutError, OSError, EOFError))


def test_reenroll_replaces_previous_device_file(codes, store):
    _, (first_id, _, _) = enroll(codes, store)
    codes._renew()
    _, (second_id, _, _) = enroll(codes, store, previous=first_id)
    assert [d.device_id for d in store.list()] == [second_id.hex()]


def test_device_count_is_bounded(store):
    for n in range(pairing.MAX_DEVICES + 3):
        store.add(bytes([n]) * 16, os.urandom(32), now=1000 + n)
    assert len(store.list()) == pairing.MAX_DEVICES
    assert store.key_for(bytes([0]) * 16) is None  # least recently used went first


def test_store_ignores_insecure_files(store):
    device = os.urandom(16)
    store.add(device, os.urandom(32))
    path = store.directory / f"{device.hex()}.json"
    os.chmod(path, 0o644)
    assert store.key_for(device) is None and store.list() == []
    os.chmod(path, 0o600)
    assert store.key_for(device) is not None
    link = store.directory / ("a" * 32 + ".json")
    link.symlink_to(path)
    assert store.key_for(bytes.fromhex("a" * 32)) is None
    path.write_text("{not json")
    assert store.key_for(device) is None


def test_store_tracks_last_use_and_forgets_all(store):
    a, b = os.urandom(16), os.urandom(16)
    store.add(a, os.urandom(32), now=100)
    store.add(b, os.urandom(32), now=200)
    store.touch(a, now=300)
    assert [d.device_id for d in store.list()] == [a.hex(), b.hex()]
    assert store.list()[0].last_used == 300 and store.list()[0].created == 100
    assert store.forget() == 2 and store.list() == []


def test_store_rejects_traversal_ids(store):
    with pytest.raises(ValueError):
        store.forget("../../etc/passwd")


def test_key_never_in_log_or_repr(codes, store, caplog):
    import logging
    caplog.set_level(logging.DEBUG)
    _, (device_id, key, _) = enroll(codes, store)
    assert key.hex() not in caplog.text and key.hex() not in repr(store.list())


def load_vectors():
    out = {}
    for line in VECTORS.read_text().splitlines():
        if line and not line.startswith("#"):
            name, _, value = line.partition("=")
            out[name.strip()] = value.strip()
    return out


def compute_vectors():
    code = b"12345678"
    nc, nh = bytes(range(0x10, 0x20)), bytes(range(0x30, 0x40))
    device_id, key = bytes(range(0x50, 0x60)), bytes(range(0x60, 0x80))
    previous = bytes(range(0x90, 0xA0))
    wrap = pairing.enroll_wrap(code, nc, nh, device_id, key)
    return {
        "code": code.decode(), "nc": nc.hex(), "nh": nh.hex(), "id": device_id.hex(), "key": key.hex(),
        "previous_id": previous.hex(),
        "enroll_client_proof": pairing.enroll_client_proof(code, nc, nh, previous).hex(),
        "wrap": wrap.hex(),
        "enroll_host_tag": pairing.enroll_host_tag(code, nc, nh, device_id, wrap).hex(),
        "ack": pairing.ack_tag(key, device_id, nc, nh).hex(),
        "auth_client_proof": pairing.auth_client_proof(key, device_id, nc, nh).hex(),
        "auth_host_proof": pairing.auth_host_proof(key, device_id, nc, nh).hex(),
        "session": pairing.session_token(key, nc, nh).hex(),
    }


def test_vectors_match_the_documented_file():
    assert load_vectors() == compute_vectors()


def test_every_label_gives_a_distinct_mac():
    labels = [pairing.L_ENROLL_C, pairing.L_ENROLL_H, pairing.L_WRAP, pairing.L_ACK,
              pairing.L_AUTH_C, pairing.L_AUTH_H, pairing.L_SESSION]
    assert len({pairing.mac(bytes(32), label, bytes(16)) for label in labels}) == len(labels)
    assert all(len(label) <= pairing.LABEL_BYTES for label in labels)


def test_touch_failure_does_not_drop_an_authenticated_session(codes, store, monkeypatch):
    _, (device_id, key, _) = enroll(codes, store)
    monkeypatch.setattr(store, "touch", lambda *a, **k: (_ for _ in ()).throw(OSError("disk full")))
    auth, token = run_host(codes, store, client_auth(device_id, key))
    assert auth.kind == "paired" and auth.token == token


def test_insecure_devices_directory_is_ignored(codes, store):
    _, (device_id, key, _) = enroll(codes, store)
    os.chmod(store.directory, 0o755)
    assert store.key_for(device_id) is None and store.list() == []
    auth, client = run_host(codes, store, client_auth(device_id, key))
    assert isinstance(auth, ValueError) and client == pairing.REJECT
