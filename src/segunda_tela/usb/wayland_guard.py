"""Read-only COSMIC display generation via the Wayland output manager.

Only the wl_display, wl_registry, wl_callback and wlr manager events used
here are interpreted. Head and mode objects are left to cosmic-randr for
the initial layout check.
"""
from __future__ import annotations

import os
import socket
import struct
import time
from pathlib import Path

DISPLAY = 1
REGISTRY = 2
WLR_MANAGER = b"zwlr_output_manager_v1"
COSMIC_MANAGER = b"zcosmic_output_manager_v1"
HEADER = struct.Struct("=II")
UINT = struct.Struct("=I")
ROUNDTRIP_TIMEOUT = 0.25


class LayoutChanged(RuntimeError):
    """The original compositor configuration cannot authorize this frame."""


def _uint(value: int) -> bytes:
    return UINT.pack(value)


def _string(value: bytes) -> bytes:
    size = len(value) + 1
    return _uint(size) + value + bytes(1 + (-size % 4))


class OutputGeneration:
    def __init__(self, conn: socket.socket):
        self.conn = conn
        self.manager = None
        self.serial = None
        self.stale = False
        self.globals: dict[bytes, int] = {}
        self.next_id = 3

    @classmethod
    def connect(cls) -> OutputGeneration:
        if "WAYLAND_SOCKET" in os.environ:
            raise LayoutChanged("não foi possível vincular as duas consultas ao mesmo socket Wayland")
        location = Path(os.environ.get("WAYLAND_DISPLAY", "wayland-0"))
        if not location.is_absolute():
            runtime = os.environ.get("XDG_RUNTIME_DIR")
            if not runtime:
                raise LayoutChanged("XDG_RUNTIME_DIR ausente para verificar o compositor")
            location = Path(runtime) / location
        conn = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            conn.settimeout(ROUNDTRIP_TIMEOUT)
            conn.connect(str(location))
            guard = cls(conn)
            try:
                guard.subscribe()
            except (OSError, struct.error) as exc:
                raise LayoutChanged("falha ao assinar as mudanças de layout do compositor") from exc
            return guard
        except Exception:
            conn.close()
            raise

    def close(self) -> None:
        self.conn.close()

    def _allocate(self) -> int:
        result = self.next_id
        if result >= 0xFF000000:
            raise LayoutChanged("limite de objetos Wayland da sessão")
        self.next_id += 1
        return result

    def _send(self, target: int, opcode: int, payload: bytes) -> None:
        self.conn.sendall(HEADER.pack(target, ((HEADER.size + len(payload)) << 16) | opcode) + payload)

    def _read(self, size: int, deadline: float) -> bytes:
        data = bytearray()
        while len(data) < size:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise LayoutChanged("compositor não confirmou a configuração a tempo")
            self.conn.settimeout(remaining)
            chunk = self.conn.recv(size - len(data))
            if not chunk:
                raise LayoutChanged("compositor desconectou a verificação de layout")
            data.extend(chunk)
        return bytes(data)

    def _roundtrip(self) -> None:
        callback = self._allocate()
        deadline = time.monotonic() + ROUNDTRIP_TIMEOUT
        self.conn.settimeout(ROUNDTRIP_TIMEOUT)
        self._send(DISPLAY, 0, _uint(callback))  # wl_display.sync
        while True:
            target, word = HEADER.unpack(self._read(HEADER.size, deadline))
            size, opcode = word >> 16, word & 0xFFFF
            if size < HEADER.size or size % 4:
                raise LayoutChanged("resposta Wayland inválida")
            payload = self._read(size - HEADER.size, deadline)
            if target == callback and opcode == 0:  # wl_callback.done
                return
            if target == DISPLAY and opcode == 0:  # wl_display.error
                raise LayoutChanged("compositor recusou a verificação de layout")
            if target == REGISTRY and opcode == 0:  # wl_registry.global
                name, length = struct.unpack_from("=II", payload)
                interface = payload[8:8 + length].rstrip(b"\0")
                if interface in (WLR_MANAGER, COSMIC_MANAGER):
                    self.globals[interface] = name
            elif target == REGISTRY and opcode == 1:  # wl_registry.global_remove
                name, = UINT.unpack(payload)
                if name in self.globals.values():
                    self.stale = True
            elif target == self.manager and opcode == 1:  # zwlr_output_manager_v1.done
                serial, = UINT.unpack(payload)
                if self.serial is not None and self.serial != serial:
                    self.stale = True
                self.serial = serial
            elif target == self.manager and opcode == 2:  # manager.finished
                self.stale = True

    def subscribe(self) -> None:
        self._send(DISPLAY, 1, _uint(REGISTRY))  # wl_display.get_registry
        self._roundtrip()
        if WLR_MANAGER not in self.globals or COSMIC_MANAGER not in self.globals or self.stale:
            raise LayoutChanged("gerenciador de saídas COSMIC indisponível")
        self.manager = self._allocate()
        # Version 1 already exposes the serial. COSMIC sends a new serial
        # to all wlr manager instances even for mirror-only changes.
        payload = _uint(self.globals[WLR_MANAGER]) + _string(WLR_MANAGER) + _uint(1) + _uint(self.manager)
        self._send(REGISTRY, 0, payload)
        self._roundtrip()
        if self.serial is None or self.stale:
            raise LayoutChanged("configuração inicial do compositor indisponível")

    def confirm(self, generation: int) -> None:
        if self.stale or self.serial != generation:
            raise LayoutChanged("o layout mudou desde a validação da saída EVDI")
        try:
            self._roundtrip()
            # COSMIC announces output changes in a compositor idle task.
            # Its first sync callback can be queued before the idle task's
            # done event. The second sync drains what followed that callback.
            if not self.stale:
                self._roundtrip()
        except LayoutChanged:
            self.stale = True
            raise
        except (OSError, struct.error) as exc:
            self.stale = True
            raise LayoutChanged("não foi possível confirmar o layout com o compositor") from exc
        if self.stale or self.serial != generation:
            raise LayoutChanged("o layout mudou desde a validação da saída EVDI")
