import socket
import threading
from types import SimpleNamespace

import pytest

from segunda_tela.usb import audio, h264


def test_audio_disabled_does_not_import_or_start_capture(monkeypatch):
    monkeypatch.setattr(audio.AudioRelay, "start", lambda *_a, **_kw: pytest.fail("audio started"))
    with h264.optional_audio(False, b"00000000", "evdi", local=True) as relay:
        assert relay is None


def test_monitor_selection_rejects_microphone_and_ambiguous_sink():
    mic = {"info": {"props": {"media.class": "Audio/Source", "node.name": "desktop", "object.serial": 11}}}
    sink = {"info": {"props": {"media.class": "Audio/Sink", "node.name": "desktop", "object.serial": 12}}}
    assert audio.sink_serial("desktop", [mic, sink]) == "12"
    for nodes in ([mic], [sink, sink], []):
        with pytest.raises(RuntimeError, match="não identificada"):
            audio.sink_serial("desktop", nodes)


def test_audio_capture_uses_only_sink_and_blocks_fallback(monkeypatch):
    pipeline = SimpleNamespace()
    props = {}
    settings = {}
    source = SimpleNamespace(set_property=lambda key, value: settings.update({key: value}))
    monkeypatch.setattr(audio, "default_sink_serial", lambda: "1234")
    # Inspect the actual setup through the bounded pipeline callback below.
    class StopDuringBuild(Exception):
        pass

    def state(_state):
        raise StopDuringBuild

    pipeline.get_by_name = lambda name: source if name == "desktop_audio" else None
    pipeline.get_bus = lambda: None
    pipeline.use_clock = lambda _clock: None
    pipeline.set_state = state
    gst = SimpleNamespace(
        parse_launch=lambda _desc: pipeline,
        Structure=SimpleNamespace(new_empty=lambda _name: SimpleNamespace(set_value=props.__setitem__)),
        SystemClock=SimpleNamespace(obtain=lambda: None),
        State=SimpleNamespace(PLAYING=1, NULL=0),
        StateChangeReturn=SimpleNamespace(FAILURE=-1),
    )
    import sys
    monkeypatch.setitem(sys.modules, "gi.repository", SimpleNamespace(Gst=gst))
    relay = audio.AudioRelay(b"00000001", False, read_exact=h264.read_exact)
    relay.mark_first_video(10)
    host, peer = socket.socketpair()
    with host, peer, pytest.raises(StopDuringBuild):
        relay._push(host)
    assert settings["target-object"] == "1234"
    assert props == dict.fromkeys((
        "stream.capture.sink", "node.dont-fallback", "node.dont-reconnect", "node.dont-move",
    ), True)


def test_audio_epoch_is_stable_when_later_video_frames_arrive():
    relay = audio.AudioRelay(b"00000002", True, read_exact=h264.read_exact)
    relay.mark_first_video(15)
    relay.mark_first_video(99)
    assert relay.epoch_ns == 15


def test_audio_authentication_opt_in_and_bad_token():
    relay = audio.AudioRelay(b"00000042", True, read_exact=h264.read_exact)
    host, peer = socket.socketpair()
    with host, peer:
        peer.sendall(b"00000043")
        with pytest.raises(ValueError, match="token AAC"):
            relay._authenticate(host)
    host, peer = socket.socketpair()
    with host, peer:
        peer.sendall(b"00000042")
        relay._authenticate(host)
        assert audio.HELLO.unpack(h264.read_exact(peer, audio.HELLO.size)) == (b"STA1", 48000, 2)


def test_audio_receiver_absent_and_disconnect_before_video_do_not_capture():
    relay = audio.AudioRelay(b"00000003", True, read_exact=h264.read_exact)
    host, peer = socket.socketpair()
    with host, peer:
        peer.close()
        relay._push(host)  # returns while waiting, before GStreamer capture
    relay.close()


def test_audio_local_reader_accepts_irregular_cadence(caplog):
    caplog.set_level("INFO")
    relay = audio.AudioRelay(b"00000004", True, read_exact=h264.read_exact)
    host, peer = socket.socketpair()
    thread = threading.Thread(target=relay._drain_local, args=(peer,))
    thread.start()
    with host:
        assert h264.read_exact(host, 8) == b"00000004"
        host.sendall(audio.HELLO.pack(b"STA1", 48000, 2))
        for seq, pts in enumerate((100, 21433, 85432), 1):
            host.sendall(audio.PACKET.pack(4, seq, pts) + b"test")
        host.sendall(audio.PACKET.pack(0, 4, 0))
    thread.join(timeout=1)
    assert not thread.is_alive()
    assert "recebeu 3 AUs" in caplog.text


def test_audio_pipeline_is_bounded_and_synthetic_has_no_desktop_source():
    assert "max-buffers=6 drop=true" in audio.pipeline_description(False)
    assert "pipewiresrc name=desktop_audio" in audio.pipeline_description(False)
    assert "audiotestsrc" in audio.pipeline_description(True)
    assert "pipewiresrc" not in audio.pipeline_description(True)
    assert "profile=lc" in audio.pipeline_description(False)
