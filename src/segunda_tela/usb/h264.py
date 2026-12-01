"""Experimental USB AVC sender. Standalone from the VNC and WFD sessions."""
from __future__ import annotations

import argparse
import hmac
import logging
import math
import re
import secrets
import select
import signal
import socket
import statistics
import struct
import subprocess
import threading
import time
from collections import deque
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from queue import Empty, SimpleQueue

from . import pairing
from .wayland_guard import LayoutChanged, OutputGeneration

from .video_mode import DEFAULT_MODE, VideoMode, parse_mode, parse_scale

PORT = 5901


def mode_matches(mode: tuple[int, int, int] | None, selected: VideoMode = DEFAULT_MODE) -> bool:
    """COSMIC often reports 59/59.95 Hz for a 60 Hz EVDI mode (int truncates)."""
    if mode is None:
        return False
    width, height, refresh = mode
    return width == selected.width and height == selected.height and abs(refresh - selected.fps) <= 1


TOKEN_DIGITS = 8  # ASCII decimal digits, leading zeros kept
TOKEN_BYTES = TOKEN_DIGITS
AUTH_TIMEOUT = 5
MAX_AUTH_FAILURES = 8  # cumulative refused attempts per listen session
HELLO = struct.Struct(">4sHHH")
PACKET = struct.Struct(">IQQ")  # AU bytes, sequence (one-based), relative PTS in us
MAX_AU = 2 * 1024 * 1024
log = logging.getLogger(__name__)


def session_token() -> bytes:
    """One random 8-digit ASCII code for this USB listen session."""
    return f"{secrets.randbelow(10 ** TOKEN_DIGITS):0{TOKEN_DIGITS}d}".encode("ascii")


def read_exact(sock, size: int, *, deadline: float | None = None) -> bytes:
    data = bytearray()
    while len(data) < size:
        if deadline is not None:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("prazo de autenticação excedido")
            sock.settimeout(remaining)
        chunk = sock.recv(size - len(data))
        if not chunk:
            raise EOFError("registro USB incompleto")
        data.extend(chunk)
    return bytes(data)


def authenticate(sock, token: bytes, mode: VideoMode = DEFAULT_MODE) -> None:
    deadline = time.monotonic() + AUTH_TIMEOUT
    if not hmac.compare_digest(read_exact(sock, TOKEN_BYTES, deadline=deadline), token):
        raise ValueError("token USB inválido")
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError("prazo de autenticação excedido")
    sock.settimeout(remaining)
    sock.sendall(HELLO.pack(b"STH1", *mode.timing))
    sock.settimeout(5)


def pipeline_description(source: str, frames: int, realtime: bool, mode: VideoMode = DEFAULT_MODE) -> str:
    if source == "evdi":
        capture = (
            "appsrc name=capture format=time is-live=true block=true "
            "max-buffers=2 max-bytes=0"
        )
    else:
        capture = f"videotestsrc pattern=ball num-buffers={frames} is-live={str(realtime).lower()}"
    # EVDI already has a producer thread and a bounded appsrc queue. The
    # test source needs its own boundary so CPU pattern generation can
    # overlap VPP/encode instead of serialising their per-frame costs.
    boundary = "" if source == "evdi" else "queue max-size-buffers=2 max-size-bytes=0 max-size-time=0 ! "
    return (
        f"{capture} ! video/x-raw,format=RGBx,width={mode.width},height={mode.height},framerate={mode.fps}/1 ! "
        f"{boundary}vapostproc ! video/x-raw(memory:VAMemory),format=NV12 ! "
        f"vah264enc qos=false rate-control=cbr target-usage=7 key-int-max={mode.fps} "
        "b-frames=0 ref-frames=1 bitrate=14000 ! "
        "h264parse config-interval=-1 ! "
        f"video/x-h264,stream-format=byte-stream,alignment=au,profile=high,level=(string){mode.encoder_levels} ! "
        "appsink name=encoded sync=false max-buffers=2 drop=false"
    )


def feed_evdi(
    gst, appsrc, monitor, stop: threading.Event, counts: dict, captured, generation: int,
    mode: VideoMode = DEFAULT_MODE,
) -> None:
    appsrc.set_property("caps", gst.Caps.from_string(
        f"video/x-raw,format=RGBx,width={mode.width},height={mode.height},framerate={mode.fps}/1"
    ))
    appsrc.set_property("do-timestamp", True)
    seq = 0
    try:
        while not stop.is_set():
            new_seq, frame, _damage = monitor.wait_frame_damage(seq, 0.2)
            try:
                if not mode_matches(monitor.mode, mode):
                    raise RuntimeError(f"EVDI precisa permanecer em {mode}")
                if new_seq <= seq or frame is None:
                    continue
                if len(frame) != mode.frame_bytes:
                    raise RuntimeError("tamanho de quadro EVDI inesperado")
                counts["evdi_skipped"] += new_seq - seq - 1 if seq else 0
                seq = new_seq
                capture_ns = time.perf_counter_ns()
                buf = gst.Buffer.new_wrapped(bytes(frame))
            finally:
                monitor.release_frame()
            buf.duration = gst.SECOND // mode.fps
            captured.put((capture_ns, generation))
            if appsrc.emit("push-buffer", buf) != gst.FlowReturn.OK:
                break
            counts["evdi_submitted"] += 1
    except Exception as exc:
        counts["capture_error"] = exc
        log.exception("Falha na captura EVDI")
        appsrc.emit("end-of-stream")


def require_receiver(sock) -> None:
    # The receiver sends nothing after authentication. Readability means the
    # peer has closed or violated the protocol, even with no frames to send.
    if select.select([sock], [], [], 0)[0]:
        raise ConnectionError("receptor encerrou ou enviou dados após a autenticação")


def owns_connector(connector: Path, edid: bytes) -> bool:
    try:
        return (connector / "edid").read_bytes() == edid
    except OSError:
        return False


def extended_output(connector: Path, edid: bytes, layout, *, scale: float = 1.0) -> bool:
    from ..display.randr import evdi_status

    name = connector.name.split("-", 1)[1]
    matches = [out for out in layout.outputs if out.name == name]
    enabled = [out for out in layout.outputs if out.enabled]
    return (
        owns_connector(connector, edid)
        and len(matches) == 1
        and matches[0].scale == scale
        and len(enabled) >= 2
        and all(out.position is not None and out.logical_size for out in enabled)
        and evdi_status(layout, {name}).ok
    )


def query_extended_output(connector: Path, edid: bytes, *, scale: float = 1.0) -> bool:
    from ..display.randr import query_layout

    layout = query_layout(timeout=0.15)
    return layout.tool == "cosmic-randr" and extended_output(connector, edid, layout, scale=scale)


def force_evdi_desktop_mode(connector_name: str, mode: VideoMode = DEFAULT_MODE, *, scale: float = 1.0) -> None:
    """Set only this session's EVDI output, at the selected scale beside the existing panel."""
    from ..display.randr import query_layout

    layout = query_layout(timeout=0.2)
    panel = next((out for out in layout.outputs if out.name.startswith("eDP")), None)
    origin_x = mode.width
    origin_y = 0
    if panel is not None and panel.position is not None and panel.logical_size:
        origin_x = panel.x + panel.logical_size[0]
        origin_y = panel.y
    subprocess.run(
        ["cosmic-randr", "mode", connector_name, str(mode.width), str(mode.height), "--refresh", str(mode.fps), "--scale", str(scale)],
        check=False, capture_output=True, timeout=3,
    )
    subprocess.run(
        ["cosmic-randr", "position", connector_name, str(origin_x), str(origin_y)],
        check=False, capture_output=True, timeout=3,
    )


def wait_for_extended_mode(monitor, sock, drm: Path = Path("/sys/class/drm"),
                           *, mode: VideoMode = DEFAULT_MODE, scale: float = 1.0) -> Path:
    if monitor.card is None:
        raise RuntimeError("o dispositivo EVDI aberto não pôde ser identificado pelo índice DRM")
    deadline = time.monotonic() + 20
    last_nudge = 0.0
    while True:
        require_receiver(sock)
        matches = [
            path for path in drm.glob(f"card{monitor.card}-*")
            if owns_connector(path, monitor.edid)
        ]
        if len(matches) == 1:
            name = matches[0].name.split("-", 1)[1]
            ready = mode_matches(monitor.mode, mode) and query_extended_output(matches[0], monitor.edid, scale=scale)
            if ready:
                return matches[0]
            now = time.monotonic()
            if now - last_nudge >= 1.0:
                force_evdi_desktop_mode(name, mode, scale=scale)
                last_nudge = now
        if time.monotonic() >= deadline:
            raise RuntimeError(f"ative a saída EVDI desta sessão como estendida em {mode}")
        log.info("Aguardando a saída EVDI estendida desta sessão (modo=%s)", monitor.mode)
        time.sleep(0.25)


def send_end(sock, next_seq: int) -> None:
    sock.sendall(PACKET.pack(0, next_seq, 0))


def create_evdi_display(mode: VideoMode):
    from ..display.virtual import create_virtual_display

    # One selected mode only: do not let COSMIC restore another saved mode.
    return create_virtual_display(
        mode.width, mode.height, fps=mode.fps, capture="evdi", defer_evdi_grab=True,
        modes=[mode.timing],
    )


def encode(sock, source: str, frames: int, realtime: bool, evdi_poll_fps: int = 60,
           audio=None, *, mode: VideoMode = DEFAULT_MODE, scale: float | None = None) -> None:
    scale = mode.default_scale if scale is None else scale
    import gi

    gi.require_version("Gst", "1.0")
    from gi.repository import GLib, Gst

    Gst.init(None)
    try:
        pipeline = Gst.parse_launch(pipeline_description(source, frames, realtime, mode))
    except GLib.Error as exc:
        raise RuntimeError(f"pipeline H.264 indisponível: {exc.message}") from exc
    out = pipeline.get_by_name("encoded")
    bus = pipeline.get_bus()
    display = feeder = connector = guard = None
    generation = None
    stop = threading.Event()
    counts = {"evdi_skipped": 0, "evdi_submitted": 0}
    first_pts = last_pts = audio_epoch = None
    n = byte_count = 0
    send_times = deque(maxlen=6000)
    capture_times = deque(maxlen=6000)
    layout_times = deque(maxlen=6000)
    captured = SimpleQueue()
    start = report = time.monotonic()
    try:
        require_receiver(sock)
        if source == "evdi":
            display = create_evdi_display(mode)
            connector = wait_for_extended_mode(display.evdi, sock, mode=mode, scale=scale)
            guard = OutputGeneration.connect()
            generation = guard.serial
            assert generation is not None
            if not query_extended_output(connector, display.evdi.edid, scale=scale):
                raise LayoutChanged("a saída EVDI deixou de estar estendida antes da captura")
            guard.confirm(generation)
            display.evdi.enable_grab()
            # Keep the selected EDID unchanged. Only this session may
            # request capture more often to avoid missing composer vblanks.
            display.evdi.fps = evdi_poll_fps
            log.info("EVDI modo=%s máximo de pedidos=%d/s", display.evdi.mode, evdi_poll_fps)
        if pipeline.set_state(Gst.State.PLAYING) == Gst.StateChangeReturn.FAILURE:
            raise RuntimeError("GStreamer recusou iniciar o pipeline")
        start = report = time.monotonic()
        if display is not None:
            feeder = threading.Thread(
                target=feed_evdi,
                args=(Gst, pipeline.get_by_name("capture"), display.evdi, stop, counts, captured, generation, mode),
                name="usb-h264-evdi", daemon=True,
            )
            feeder.start()
        last_n = 0
        while frames == 0 or n < frames:
            require_receiver(sock)
            sample = out.emit("try-pull-sample", Gst.SECOND // 5)
            coded_at = time.perf_counter_ns()
            message = bus.pop_filtered(Gst.MessageType.ERROR)
            if message is not None:
                cause, debug = message.parse_error()
                raise RuntimeError(f"{cause} ({debug})")
            if "capture_error" in counts:
                raise RuntimeError("captura EVDI interrompida") from counts["capture_error"]
            require_receiver(sock)
            capture_ns = coded_at
            if guard is not None:
                check_started = time.perf_counter_ns()
                frame_generation = generation
                if sample is not None:
                    try:
                        capture_ns, frame_generation = captured.get_nowait()
                    except Empty as exc:
                        raise RuntimeError("AU sem quadro EVDI correspondente") from exc
                    capture_times.append((coded_at - capture_ns) / 1_000_000)
                try:
                    if not owns_connector(connector, display.evdi.edid):
                        raise LayoutChanged("identidade do conector EVDI mudou")
                    guard.confirm(frame_generation)
                except LayoutChanged:
                    stop.set()
                    sock.settimeout(0.2)
                    send_end(sock, n + 1)
                    raise
                layout_times.append((time.perf_counter_ns() - check_started) / 1_000_000)
            if sample is not None:
                buf = sample.get_buffer()
                if not 0 < buf.get_size() <= MAX_AU:
                    raise ValueError("tamanho H.264 fora do limite")
                if buf.pts == Gst.CLOCK_TIME_NONE or (last_pts is not None and buf.pts <= last_pts):
                    raise RuntimeError("PTS H.264 ausente, repetido ou fora de ordem")
                if first_pts is None:
                    first_pts = buf.pts
                    log.info("H.264 negociado %s", sample.get_caps().to_string())
                last_pts = buf.pts
                payload = buf.extract_dup(0, buf.get_size())
                payload = wire_parameter_sets(payload, mode, required=n == 0)
                before_send = time.perf_counter_ns()
                pts_us = (buf.pts - first_pts) // 1000
                if audio is not None:
                    if audio_epoch is None:
                        audio_epoch = capture_ns
                        audio.mark_first_video(audio_epoch)
                    if source == "evdi":
                        pts_us = (capture_ns - audio_epoch) // 1000
                sock.sendall(PACKET.pack(len(payload), n + 1, pts_us) + payload)
                send_times.append((time.perf_counter_ns() - before_send) / 1_000_000)
                n += 1
                byte_count += len(payload)
            elif out.get_property("eos"):
                break
            now = time.monotonic()
            if now - report >= 5:
                log.info("janela AUs=%.2f/s EVDI acumulado=%s", (n - last_n) / (now - report), counts)
                report, last_n = now, n
        if (frames and n != frames) or n == 0:
            raise RuntimeError(f"stream terminou com {n} AUs de {frames or 'tamanho indefinido'}")
        send_end(sock, n + 1)
    finally:
        elapsed = time.monotonic() - start
        stop.set()
        pipeline.set_state(Gst.State.NULL)
        if feeder is not None:
            feeder.join(timeout=2)
        if guard is not None:
            guard.close()
        if display is not None:
            display.close()
        if send_times:
            log.info(
                "host AUs=%d duração=%.3fs fps=%.2f H264=%.2f Mbit/s "
                "send mediana=%.3fms p95=%.3fms (%d amostras recentes) %s",
                n, elapsed, n / elapsed, byte_count * 8 / elapsed / 1e6,
                statistics.median(send_times), percentile_95(send_times), len(send_times), counts,
            )

        if capture_times:
            log.info("EVDI entregue → AU mediana=%.3fms p95=%.3fms (%d amostras recentes)",
                     statistics.median(capture_times), percentile_95(capture_times), len(capture_times))
        if layout_times:
            log.info("verificação de layout mediana=%.3fms p95=%.3fms (%d amostras recentes)",
                     statistics.median(layout_times), percentile_95(layout_times), len(layout_times))


def percentile_95(samples) -> float:
    return sorted(samples)[math.ceil(0.95 * len(samples)) - 1]


def wire_parameter_sets(data: bytes, mode: VideoMode, *, required: bool) -> bytes:
    # High 4.0 is a stricter subset of High 4.1: same MaxFS/MaxMBPS/DPB,
    # smaller bitrate/CPB and stricter MinCR. Only raise this declaration;
    # never lower a level or change profile, coded dimensions or syntax.
    # Some VA versions choose minimum 4.0 for our two small 60Hz modes.
    if mode.level_idc == 41:
        updated = bytearray(data)
        for prefix in re.finditer(rb"\x00\x00\x00?\x01", data):
            index = prefix.end()
            if (index + 4 <= len(data) and data[index] & 31 == 7
                    and data[index + 1] == 100 and data[index + 3] == 40):
                updated[index + 3] = 41
        data = bytes(updated)
    validate_parameter_sets(data, mode, required=required)
    return data


def validate_parameter_sets(data: bytes, mode: VideoMode, *, required: bool = True) -> None:
    nals = [nal for nal in re.split(rb"\x00\x00\x00?\x01", data) if nal]
    sps_list = [nal for nal in nals if nal[0] & 31 == 7]
    if required and not sps_list:
        raise ValueError("SPS ausente no primeiro quadro")
    for sps in sps_list:
        if len(sps) < 4 or (sps[1], sps[3]) != (100, mode.level_idc):
            raise ValueError(f"SPS precisa declarar H.264 High {mode.level}")
    if required and not any(nal[0] & 31 == 8 for nal in nals):
        raise ValueError("PPS ausente no primeiro quadro")


def drain_local(conn, token: bytes, mode: VideoMode = DEFAULT_MODE) -> int:
    with conn:
        conn.settimeout(10)
        conn.sendall(token)
        if HELLO.unpack(read_exact(conn, HELLO.size)) != (b"STH1", *mode.timing):
            raise ValueError(f"HELLO não corresponde ao modo {mode}")
        count, last_pts = 0, -1
        while True:
            size, seq, pts = PACKET.unpack(read_exact(conn, PACKET.size))
            if seq != count + 1:
                raise ValueError("sequência de quadros inválida")
            if size == 0 and pts == 0:
                return count
            if not 0 < size <= MAX_AU or pts <= last_pts:
                raise ValueError("tamanho ou PTS do quadro inválido")
            data = read_exact(conn, size)
            if not data.startswith((b"\x00\x00\x01", b"\x00\x00\x00\x01")):
                raise ValueError("AU H.264 sem código inicial Annex B")
            validate_parameter_sets(data, mode, required=count == 0)
            count, last_pts = seq, pts


@contextmanager
def optional_audio(enabled: bool, token: bytes, source: str, *, local: bool):
    if not enabled:
        yield None
        return
    from .audio import AudioRelay

    relay = AudioRelay(token, synthetic=source == "synthetic", read_exact=read_exact)
    # Both pipelines use the GStreamer system clock. Initialise before the
    # audio thread can accept its connection.
    import gi

    gi.require_version("Gst", "1.0")
    from gi.repository import Gst

    Gst.init(None)
    relay.start(local=local)
    try:
        yield relay
    finally:
        relay.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", type=parse_mode, default=DEFAULT_MODE,
                        help="modo USB WxH@FPS (padrão: %(default)s); lista fechada")
    parser.add_argument("--scale", type=parse_scale, default=None,
                        help="escala EVDI: 1, 1.25, 1.5 ou 2 (padrão por modo)")
    parser.add_argument("--source", choices=("synthetic", "evdi"), default="synthetic")
    parser.add_argument("--frames", type=int, help="padrão: 600 no sintético e ilimitado com EVDI")
    parser.add_argument("--evdi-poll-fps", type=int, choices=(60, 90, 120), default=60,
                        help="limite de solicitações EVDI neste protótipo")
    parser.add_argument("--realtime", action="store_true", help="cadenciar fonte sintética a 60 fps")
    parser.add_argument("--audio", action="store_true", help="AAC estéreo opcional na porta 5902")
    parser.add_argument("--listen", action="store_true", help="ouvir só em 127.0.0.1 para adb reverse manual")
    args = parser.parse_args()
    frames = args.frames if args.frames is not None else (600 if args.source == "synthetic" else 0)
    if frames < 0 or (args.source == "synthetic" and frames == 0):
        parser.error("use --frames positivo no modo sintético e ≥0 com EVDI")
    if args.source == "evdi" and not args.listen:
        parser.error("EVDI cria uma saída real e exige --listen explícito")
    if args.audio and args.source == "synthetic" and not args.realtime:
        parser.error("o ensaio de áudio sintético exige --realtime")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    token = session_token()
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    try:
        if args.listen:
            codes = pairing.CodeBook(
                lambda code: print(f"Novo código desta sessão: {code.decode('ascii')}", flush=True))
            store = pairing.DeviceStore()
            hello = HELLO.pack(b"STH1", *args.mode.timing)
            with socket.create_server(("127.0.0.1", PORT)) as server:
                server.settimeout(1.0)
                print(f"Porta USB {PORT}. Código desta sessão: {codes.code.decode('ascii')}", flush=True)
                failures = 0
                while True:
                    codes.tick()
                    try:
                        conn, _ = server.accept()
                    except socket.timeout:
                        continue
                    with conn:
                        conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                        try:
                            auth = pairing.host_handshake(conn, codes, store, hello, read_exact, timeout=AUTH_TIMEOUT)
                            conn.settimeout(5)
                        except (OSError, EOFError, TimeoutError, ValueError):
                            failures += 1
                            log.warning(
                                "Conexão USB recusada na autenticação (%d/%d)",
                                failures, MAX_AUTH_FAILURES,
                            )
                            if failures >= MAX_AUTH_FAILURES:
                                raise RuntimeError("pareamento USB encerrado após falhas de autenticação")
                            continue
                        log.info("Aparelho autenticado (%s%s)", auth.kind,
                                 f" {pairing.short_id(auth.device_id)}" if auth.device_id else "")
                        with optional_audio(args.audio, auth.token, args.source, local=False) as relay:
                            encode(conn, args.source, frames, args.realtime, args.evdi_poll_fps, relay, mode=args.mode, scale=args.scale)
                        break
        else:
            host, receiver = socket.socketpair()
            with ThreadPoolExecutor(max_workers=1) as pool:
                counted = pool.submit(drain_local, receiver, token, args.mode)
                with host:
                    authenticate(host, token, args.mode)
                    with optional_audio(args.audio, token, args.source, local=True) as relay:
                        encode(host, args.source, frames, args.realtime, audio=relay, mode=args.mode, scale=args.scale)
                log.info("socket local recebeu %d AUs", counted.result())
        return 0
    except KeyboardInterrupt:
        log.info("USB H.264 encerrado por sinal")
        return 130
    except (OSError, EOFError, RuntimeError, ValueError, ImportError) as exc:
        log.error("USB H.264 interrompido: %s", exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
