"""Optional AAC-LC desktop audio on a connection independent of USB video."""
from __future__ import annotations

import hmac
import json
import logging
import select
import socket
import struct
import subprocess
import threading
import time

PORT = 5902
RATE = 48000
CHANNELS = 2
BITRATE = 128000
MAX_AU = 8192
MAX_AUTH_FAILURES = 8  # cumulative refused attempts per audio listen session
HELLO = struct.Struct(">4sIB")
PACKET = struct.Struct(">IQQ")
log = logging.getLogger(__name__)


def sink_serial(sink_name: str, nodes: list[dict]) -> str:
    matches = []
    for obj in nodes:
        props = obj.get("info", {}).get("props", {})
        if props.get("media.class") == "Audio/Sink" and props.get("node.name") == sink_name:
            matches.append(str(props.get("object.serial", "")))
    if len(matches) != 1 or not matches[0].isascii() or not matches[0].isdigit():
        raise RuntimeError("saída de áudio PipeWire não identificada com segurança")
    return matches[0]


def default_sink_serial() -> str:
    try:
        sink = subprocess.check_output(
            ["pactl", "get-default-sink"], text=True, timeout=2,
        ).strip()
        graph = json.loads(subprocess.check_output(["pw-dump", "Node"], text=True, timeout=2))
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise RuntimeError("não foi possível verificar a saída de áudio PipeWire") from exc
    return sink_serial(sink, graph)


def pipeline_description(synthetic: bool) -> str:
    source = ("audiotestsrc is-live=true wave=sine freq=1000 volume=0.15"
              if synthetic else "pipewiresrc name=desktop_audio")
    return (
        f"{source} ! audioconvert ! audioresample ! audio/x-raw,rate={RATE},channels={CHANNELS} ! "
        f"avenc_aac bitrate={BITRATE} ! aacparse ! "
        f"audio/mpeg,mpegversion=4,stream-format=raw,profile=lc,rate={RATE},channels={CHANNELS} ! "
        "appsink name=encoded_audio sync=false max-buffers=6 drop=true wait-on-eos=false"
    )


class AudioRelay:
    def __init__(self, token: bytes, synthetic: bool, *, read_exact):
        self.token = token
        self.synthetic = synthetic
        self.read_exact = read_exact
        self.epoch_ns = 0
        self.ready = threading.Event()
        self.stop = threading.Event()
        self.thread = None

    def mark_first_video(self, capture_ns: int) -> None:
        if not self.ready.is_set():
            self.epoch_ns = capture_ns
            self.ready.set()

    def start(self, *, local: bool) -> None:
        self.thread = threading.Thread(
            target=self._run_local if local else self._listen, name="usb-aac", daemon=True,
        )
        self.thread.start()

    def close(self) -> None:
        self.stop.set()
        self.ready.set()
        if self.thread is not None:
            self.thread.join(timeout=5)
            if self.thread.is_alive():
                log.warning("thread AAC ainda está encerrando")

    def _listen(self) -> None:
        try:
            failures = 0
            with socket.create_server(("127.0.0.1", PORT)) as listener:
                while not self.stop.is_set():
                    if not select.select([listener], [], [], 0.1)[0]:
                        continue
                    conn, _ = listener.accept()
                    with conn:
                        conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                        try:
                            self._authenticate(conn)
                        except (OSError, EOFError, TimeoutError, ValueError):
                            failures += 1
                            log.warning(
                                "conexão AAC recusada na autenticação (%d/%d)",
                                failures, MAX_AUTH_FAILURES,
                            )
                            if failures >= MAX_AUTH_FAILURES:
                                raise RuntimeError("pareamento AAC encerrado após falhas de autenticação")
                            continue
                        self._push(conn)
                        return
        except Exception as exc:
            log.warning("áudio USB indisponível, vídeo segue: %s", exc)

    def _run_local(self) -> None:
        host, peer = socket.socketpair()

        def push():
            with host:
                self._authenticate(host)
                self._push(host)

        reader = threading.Thread(target=self._drain_local, args=(peer,), name="usb-aac-local", daemon=True)
        reader.start()
        try:
            push()
        except Exception as exc:
            log.warning("áudio sintético indisponível: %s", exc)
        finally:
            reader.join(timeout=2)

    def _authenticate(self, conn) -> None:
        given = self.read_exact(conn, len(self.token), deadline=time.monotonic() + 1)
        if not hmac.compare_digest(self.token, given):
            raise ValueError("token AAC inválido")
        conn.settimeout(0.25)
        conn.sendall(HELLO.pack(b"STA1", RATE, CHANNELS))

    def _drain_local(self, conn) -> None:
        n = total = 0
        first = last = None
        try:
            with conn:
                conn.settimeout(5)
                conn.sendall(self.token)
                if HELLO.unpack(self.read_exact(conn, HELLO.size)) != (b"STA1", RATE, CHANNELS):
                    raise ValueError("formato AAC inválido")
                while True:
                    length, seq, pts = PACKET.unpack(self.read_exact(conn, PACKET.size))
                    if seq != n + 1:
                        raise ValueError("sequência AAC inválida")
                    if length == 0 and pts == 0:
                        break
                    if not 0 < length <= MAX_AU or (last is not None and pts <= last):
                        raise ValueError("tamanho ou PTS AAC inválido")
                    self.read_exact(conn, length)
                    first = pts if first is None else first
                    last = pts
                    total += length
                    n += 1
            duration = (last - first) / 1e6 + 1024 / RATE if n else 0
            log.info("socket AAC local recebeu %d AUs, %.1f kbit/s", n, total * 8 / duration / 1000 if n else 0)
        except (OSError, EOFError, ValueError) as exc:
            log.warning("análise AAC local interrompida: %s", exc)

    def _push(self, conn) -> None:
        while not self.ready.wait(0.1):
            if select.select([conn], [], [], 0)[0]:
                return
        if self.stop.is_set():
            conn.sendall(PACKET.pack(0, 1, 0))
            return
        from gi.repository import Gst

        pipeline = Gst.parse_launch(pipeline_description(self.synthetic))
        if not self.synthetic:
            source = pipeline.get_by_name("desktop_audio")
            source.set_property("target-object", default_sink_serial())
            properties = Gst.Structure.new_empty("usb-audio")
            for key in ("stream.capture.sink", "node.dont-fallback", "node.dont-reconnect", "node.dont-move"):
                properties.set_value(key, True)
            source.set_property("stream-properties", properties)
        clock = Gst.SystemClock.obtain()
        pipeline.use_clock(clock)
        sink = pipeline.get_by_name("encoded_audio")
        bus = pipeline.get_bus()
        count = 0
        last_pts = -1
        try:
            if pipeline.set_state(Gst.State.PLAYING) == Gst.StateChangeReturn.FAILURE:
                raise RuntimeError("GStreamer recusou a rota AAC")
            before = time.monotonic_ns()
            clock_ns = clock.get_time()
            clock_offset = (before + time.monotonic_ns()) // 2 - clock_ns
            while not self.stop.is_set():
                if select.select([conn], [], [], 0)[0]:
                    raise ConnectionError("receptor de áudio desconectou")
                sample = sink.emit("try-pull-sample", Gst.SECOND // 10)
                error = bus.pop_filtered(Gst.MessageType.ERROR)
                if error is not None:
                    message, _debug = error.parse_error()
                    raise RuntimeError(message.message)
                if sample is None:
                    if sink.get_property("eos"):
                        break
                    continue
                buf = sample.get_buffer()
                running_ns = sample.get_segment().to_running_time(Gst.Format.TIME, buf.pts)
                if running_ns == Gst.CLOCK_TIME_NONE or not 0 < buf.get_size() <= MAX_AU:
                    raise RuntimeError("AU AAC sem timestamp ou tamanho válido")
                media_ns = pipeline.get_base_time() + running_ns + clock_offset - self.epoch_ns
                pts = media_ns // 1000
                if pts < 0:
                    continue
                if pts <= last_pts:
                    raise RuntimeError("PTS AAC fora de ordem")
                payload = buf.extract_dup(0, buf.get_size())
                conn.sendall(PACKET.pack(len(payload), count + 1, pts) + payload)
                count += 1
                last_pts = pts
            conn.sendall(PACKET.pack(0, count + 1, 0))
        finally:
            pipeline.set_state(Gst.State.NULL)
            log.info("AAC USB encerrou após %d AUs", count)
