"""Remembered USB pairing (issue #10). Wire format: docs/USB-PAIRING.md.

Standard library only. The 8-digit code is only a one-time enrolment
credential; later sessions use a 256-bit per-device key that never crosses
the wire and never appears in argv, environment or logs.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
from pathlib import Path
import secrets
import stat
import time
from typing import Callable, NamedTuple

log = logging.getLogger(__name__)

MAGIC = b"STP1"
OP_ENROLL = 1
OP_AUTH = 2
HEADER_BYTES = 8  # magic(4) + op(1) + three zero bytes; same size as the legacy code
NONCE_BYTES = ID_BYTES = 16
KEY_BYTES = MAC_BYTES = 32
CODE_DIGITS = 8
CODE_TTL = 300.0  # seconds
MAX_WRONG_CODES = 3
REJECT = b"\x00"
ACCEPT = b"\x01"

L_ENROLL_C = b"STP1-enroll-c"
L_ENROLL_H = b"STP1-enroll-h"
L_WRAP = b"STP1-wrap"
L_ACK = b"STP1-ack"
L_AUTH_C = b"STP1-auth-c"
L_AUTH_H = b"STP1-auth-h"
L_SESSION = b"STP1-session"


VERSION = b"\x01"
LABEL_BYTES = 16
MAX_DEVICES = 8


def mac(key: bytes, label: bytes, *parts: bytes) -> bytes:
    """HMAC-SHA-256 over version byte, fixed-size label and fixed-size fields."""
    if len(label) > LABEL_BYTES:
        raise ValueError("rótulo longo demais")
    return hmac.new(key, VERSION + label.ljust(LABEL_BYTES, b"\0") + b"".join(parts), hashlib.sha256).digest()


def header(op: int) -> bytes:
    return MAGIC + bytes([op]) + b"\0\0\0"


def parse_header(raw: bytes) -> int | None:
    """Return the v2 op, or None for the legacy 8-digit code. Raise on junk."""
    if len(raw) != HEADER_BYTES:
        raise ValueError("cabeçalho inválido")
    if all(0x30 <= b <= 0x39 for b in raw):
        return None
    if raw[:4] != MAGIC or raw[5:] != b"\0\0\0" or raw[4] not in (OP_ENROLL, OP_AUTH):
        raise ValueError("cabeçalho inválido")
    return raw[4]


def enroll_client_proof(code: bytes, nc: bytes, nh: bytes, previous_id: bytes) -> bytes:
    return mac(code, L_ENROLL_C, nc, nh, previous_id)


def enroll_wrap(code: bytes, nc: bytes, nh: bytes, device_id: bytes, key: bytes) -> bytes:
    pad = mac(code, L_WRAP, nc, nh, device_id)
    return bytes(a ^ b for a, b in zip(key, pad))


def enroll_host_tag(code: bytes, nc: bytes, nh: bytes, device_id: bytes, wrap: bytes) -> bytes:
    return mac(code, L_ENROLL_H, nc, nh, device_id, wrap)


def ack_tag(key: bytes, device_id: bytes, nc: bytes, nh: bytes) -> bytes:
    return mac(key, L_ACK, device_id, nc, nh)


def auth_client_proof(key: bytes, device_id: bytes, nc: bytes, nh: bytes) -> bytes:
    return mac(key, L_AUTH_C, device_id, nc, nh)


def auth_host_proof(key: bytes, device_id: bytes, nc: bytes, nh: bytes) -> bytes:
    return mac(key, L_AUTH_H, device_id, nc, nh)


def session_token(key: bytes, nc: bytes, nh: bytes) -> bytes:
    return mac(key, L_SESSION, nc, nh)


# ------------------------------------------------------------------- store

def default_devices_dir() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME")
    root = Path(base) if base and os.path.isabs(base) else Path.home() / ".config"
    return root / "segunda-tela" / "devices"


class Device(NamedTuple):
    device_id: str  # 32 lowercase hex characters
    created: int
    last_used: int


def short_id(device_id: bytes | str) -> str:
    text = device_id.hex() if isinstance(device_id, bytes) else device_id
    return text[:8]


class DeviceStore:
    """One 0600 file per paired device inside a 0700 directory."""

    def __init__(self, directory: Path | None = None):
        self.directory = Path(directory) if directory else default_devices_dir()

    def _prepare(self) -> None:
        self.directory.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.directory.mkdir(exist_ok=True, mode=0o700)
        info = self.directory.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid():
            raise OSError("diretório de aparelhos não pertence a este usuário")
        if info.st_mode & 0o077:
            os.chmod(self.directory, 0o700)

    def _path(self, device_id: str) -> Path:
        if len(device_id) != 2 * ID_BYTES or any(c not in "0123456789abcdef" for c in device_id):
            raise ValueError("id de aparelho inválido")
        return self.directory / f"{device_id}.json"

    def _directory_ok(self) -> bool:
        try:
            info = self.directory.lstat()
        except OSError:
            return False
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            log.warning("diretório de aparelhos ignorado: dono ou permissões inseguros")
            return False
        return True

    def _read(self, path: Path) -> dict | None:
        if not self._directory_ok():
            return None
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        except OSError:
            return None
        with os.fdopen(fd, "rb") as handle:
            info = os.fstat(handle.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
                log.warning("arquivo de aparelho ignorado: dono ou permissões inseguros")
                return None
            try:
                data = json.loads(handle.read(4096))
                key = base64.b64decode(data["key"], validate=True)
                ok = (data["version"] == 1 and data["id"] == path.stem and len(key) == KEY_BYTES
                      and isinstance(data["created"], int) and isinstance(data["last_used"], int))
            except (ValueError, KeyError, TypeError):
                return None
        return dict(data, key=key) if ok else None

    def _write(self, device_id: str, key: bytes, created: int, last_used: int) -> None:
        self._prepare()
        payload = json.dumps({"version": 1, "id": device_id, "key": base64.b64encode(key).decode("ascii"),
                              "created": created, "last_used": last_used}).encode("ascii")
        target = self._path(device_id)
        temp = self.directory / f".{device_id}.{secrets.token_hex(4)}.tmp"
        fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp, target)
        except BaseException:
            temp.unlink(missing_ok=True)
            raise

    def add(self, device_id: bytes, key: bytes, now: int | None = None, *, replace: bytes | None = None) -> None:
        """Store a new device. `replace` is the id this device held before (authenticated by the code)."""
        if len(device_id) != ID_BYTES or len(key) != KEY_BYTES:
            raise ValueError("tamanho de id ou chave inválido")
        stamp = int(time.time() if now is None else now)
        self._write(device_id.hex(), key, stamp, stamp)
        if replace and replace != device_id and len(replace) == ID_BYTES:
            self.forget(replace.hex())
        for old in self.list()[MAX_DEVICES:]:  # list() is newest-use first
            self.forget(old.device_id)

    def key_for(self, device_id: bytes) -> bytes | None:
        if len(device_id) != ID_BYTES:
            return None
        data = self._read(self._path(device_id.hex()))
        return data["key"] if data else None

    def touch(self, device_id: bytes, now: int | None = None) -> None:
        data = self._read(self._path(device_id.hex()))
        if data:
            self._write(device_id.hex(), data["key"], data["created"], int(time.time() if now is None else now))

    def list(self) -> list[Device]:
        try:
            names = sorted(self.directory.glob("*.json"))
        except OSError:
            return []
        devices = []
        for path in names:
            data = self._read(path)
            if data:
                devices.append(Device(data["id"], data["created"], data["last_used"]))
        return sorted(devices, key=lambda d: d.last_used, reverse=True)

    def forget(self, device_id: str | None = None) -> int:
        """Delete one device, or every device when `device_id` is None."""
        if device_id is not None:
            targets = [self._path(device_id)]
        else:
            try:
                targets = list(self.directory.glob("*.json"))
            except OSError:
                targets = []
        removed = 0
        for path in targets:
            try:
                path.unlink()
                removed += 1
            except FileNotFoundError:
                pass
        return removed


# ------------------------------------------------------------- one-time code

class CodeBook:
    """The pairing code: single use, expires, rotates after wrong proofs."""

    def __init__(self, on_new: Callable[[bytes], None] | None = None, *, clock: Callable[[], float] = time.monotonic,
                 ttl: float = CODE_TTL, max_wrong: int = MAX_WRONG_CODES):
        self._clock, self._ttl, self._max_wrong, self._on_new = clock, ttl, max_wrong, on_new
        self.rotations = 0
        self._renew()

    def _renew(self) -> None:
        self.code = f"{secrets.randbelow(10 ** CODE_DIGITS):0{CODE_DIGITS}d}".encode("ascii")
        self._expires = self._clock() + self._ttl
        self._wrong = 0
        self._used = False

    def rotate(self) -> None:
        self._renew()
        self.rotations += 1
        if self._on_new:
            self._on_new(self.code)

    def tick(self) -> None:
        """Replace an expired, unused code. A used code stays spent."""
        if not self._used and self._clock() >= self._expires:
            self.rotate()

    def usable(self, code: bytes) -> bool:
        """True while `code` is still the live, unused code."""
        return not self._used and self._clock() < self._expires and hmac.compare_digest(code, self.code)

    def current(self) -> bytes | None:
        self.tick()
        return None if self._used else self.code

    def wrong(self) -> None:
        self._wrong += 1
        if self._wrong >= self._max_wrong:
            self.rotate()

    def consume(self) -> None:
        self._used = True


# ----------------------------------------------------------------- handshake

class Authenticated(NamedTuple):
    kind: str  # "legacy", "enroll" or "paired"
    token: bytes  # secret for the audio port
    device_id: bytes | None


def host_handshake(sock, codes: CodeBook, store: DeviceStore, hello: bytes, read_exact, *,
                   timeout: float = 5.0) -> Authenticated:
    """Authenticate one connection; send HELLO only on success.

    Raises on any failure without telling the client anything except the
    single REJECT byte for an unknown or forgotten device id.
    """
    deadline = time.monotonic() + timeout
    raw = read_exact(sock, HEADER_BYTES, deadline=deadline)
    op = parse_header(raw)
    if op is not None:
        return _v2(sock, op, codes, store, hello, read_exact, deadline)
    code = codes.current()
    if code is None or not hmac.compare_digest(raw, code):
        if code is not None:
            codes.wrong()
        raise ValueError("canal código: inválido")
    codes.consume()
    _send(sock, hello, deadline)
    return Authenticated("legacy", raw, None)


def _send(sock, data: bytes, deadline: float) -> None:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError("prazo de autenticação excedido")
    sock.settimeout(remaining)
    sock.sendall(data)


def _v2(sock, op, codes, store, hello, read_exact, deadline) -> Authenticated:
    if op == OP_ENROLL:
        # A well-formed ENROLL always gets nh, so an old host (which closes
        # before this point) is distinguishable from a refused code.
        nc = read_exact(sock, NONCE_BYTES, deadline=deadline)
        previous = read_exact(sock, ID_BYTES, deadline=deadline)
        nh = secrets.token_bytes(NONCE_BYTES)
        _send(sock, nh, deadline)
        proof = read_exact(sock, MAC_BYTES, deadline=deadline)
        code = codes.current()
        if code is None:
            raise ValueError("canal código: já usado")
        if not hmac.compare_digest(proof, enroll_client_proof(code, nc, nh, previous)):
            codes.wrong()
            raise ValueError("canal código: prova inválida")
        device_id, key = secrets.token_bytes(ID_BYTES), secrets.token_bytes(KEY_BYTES)
        wrap = enroll_wrap(code, nc, nh, device_id, key)
        _send(sock, device_id + wrap + enroll_host_tag(code, nc, nh, device_id, wrap), deadline)
        ack = read_exact(sock, MAC_BYTES, deadline=deadline)
        if not hmac.compare_digest(ack, ack_tag(key, device_id, nc, nh)):
            raise ValueError("canal código: confirmação inválida")
        if not codes.usable(code):
            raise ValueError("canal código: expirou durante o pareamento")
        store.add(device_id, key, replace=previous)
        codes.consume()
        _send(sock, hello, deadline)
        return Authenticated("enroll", session_token(key, nc, nh), device_id)
    device_id = read_exact(sock, ID_BYTES, deadline=deadline)
    nc = read_exact(sock, NONCE_BYTES, deadline=deadline)
    key = store.key_for(device_id)
    if key is None:
        _send(sock, REJECT, deadline)
        raise ValueError("canal chave: aparelho desconhecido ou esquecido")
    nh = secrets.token_bytes(NONCE_BYTES)
    _send(sock, ACCEPT + nh, deadline)
    proof = read_exact(sock, MAC_BYTES, deadline=deadline)
    if not hmac.compare_digest(proof, auth_client_proof(key, device_id, nc, nh)):
        raise ValueError("canal chave: prova inválida")
    _send(sock, auth_host_proof(key, device_id, nc, nh) + hello, deadline)
    try:
        store.touch(device_id)
    except (OSError, ValueError):  # bookkeeping only; never drop an authenticated session
        log.warning("último uso não registrado")
    return Authenticated("paired", session_token(key, nc, nh), device_id)
