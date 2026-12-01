package br.segundatela.usb;

import android.media.MediaCodec;
import android.media.MediaCodecInfo;
import android.media.MediaCodecList;
import android.media.MediaFormat;
import android.os.Handler;
import android.os.HandlerThread;
import android.util.Log;
import android.view.Surface;

import java.io.BufferedInputStream;
import java.io.DataInputStream;
import java.io.IOException;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.security.SecureRandom;
import java.util.Arrays;
import java.util.Locale;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;

final class UsbReceiver implements Runnable {
    static final String TAG = "SegundaTelaUsb";
    private static final int PORT = 5901;
    private static final int MAX_AU = 2 * 1024 * 1024;
    private static final String MIME = MediaFormat.MIMETYPE_VIDEO_AVC;

    interface Status {
        void update(UsbReceiver source, String text, boolean ended);
        default void mode(UsbReceiver source, UsbVideoMode mode) {}
    }

    private static final class Packet {
        final byte[] data;
        final long seq;
        final long pts;
        final long arrivalNs;

        Packet(byte[] data, long seq, long pts) {
            this.data = data;
            this.seq = seq;
            this.pts = pts;
            this.arrivalNs = System.nanoTime();
        }
    }

    private static final Packet END = new Packet(null, 0, 0);

    private final Surface surface;
    private final byte[] code;  // null: authenticate with the stored key
    private final PairingVault vault;
    private final boolean withAudio;
    private final SecureRandom random = new SecureRandom();
    private volatile byte[] sessionToken;
    private final Status listener;
    private final ArrayBlockingQueue<Packet> packets = new ArrayBlockingQueue<>(4);
    private final AtomicBoolean closed = new AtomicBoolean();
    private final Metrics metrics = new Metrics();
    private final UsbMediaClock mediaClock;
    private volatile UsbAudio audio;
    private volatile Socket connection;
    private volatile String readerFailure;
    private volatile UsbVideoMode mode;

    /** `code` is the typed 8-digit code (first pairing) or null to use the key stored in `vault`. */
    UsbReceiver(Surface surface, String code, PairingVault vault, boolean withAudio, Status listener) {
        this.surface = surface;
        this.code = code == null ? null : code.getBytes(StandardCharsets.US_ASCII);
        this.vault = vault;
        this.withAudio = withAudio;
        this.listener = listener;
        this.mediaClock = withAudio ? new UsbMediaClock() : null;
    }

    void close() {
        closed.set(true);
        UsbAudio playing = audio;
        if (playing != null) playing.close();
        byte[] secret = sessionToken;  // UsbAudio holds its own copy
        if (secret != null) Arrays.fill(secret, (byte) 0);
        closeSocket();
    }

    private void closeSocket() {
        Socket socket = connection;
        if (socket != null) {
            try {
                socket.close();
            } catch (IOException ignored) {
                // Closing the socket cancels a pending read.
            }
        }
    }

    @Override public void run() {
        Thread reader = new Thread(this::read, "usb-h264-read");
        reader.start();
        String reason;
        try {
            decode();
            reason = readerFailure != null ? readerFailure
                    : closed.get() ? "Encerrado pelo operador" : "Fim do stream USB";
        } catch (Exception e) {
            reason = closed.get() ? "Encerrado" : "Decoder: " + e.getMessage();
            if (!closed.get()) Log.e(TAG, reason, e);
        } finally {
            close();
            reader.interrupt();
            joinReader(reader);
        }
        String result = reason + " | " + metrics.completeness() + " | " + metrics.summary(System.nanoTime());
        Log.i(TAG, result);
        listener.update(this, result, true);
    }

    private static void joinReader(Thread reader) {
        try {
            reader.join(1000);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        }
    }

    private void read() {
        try {
            boolean legacy = false;
            while (true) {
                try (Socket socket = new Socket()) {
                    connection = socket;
                    if (closed.get()) return;
                    socket.connect(new InetSocketAddress("127.0.0.1", PORT), 5000);
                    socket.setSoTimeout(5000);  // whole handshake; the stream timeout comes after it
                    socket.setTcpNoDelay(true);
                    DataInputStream in = new DataInputStream(new BufferedInputStream(socket.getInputStream(), 65536));
                    Pending pending;
                    try {
                        pending = handshake(socket, in, legacy);
                    } catch (UsbPairing.OldHost old) {
                        // Only an immediate close with no byte, only while enrolling: retry once with the old code flow.
                        if (legacy || code == null) throw old;
                        legacy = true;
                        continue;
                    }
                    socket.setSoTimeout(30000);
                    mode = UsbVideoMode.readHello(in);
                    pending.commit(vault);
                    readStream(socket, in);
                    return;
                }
            }
        } catch (IOException e) {
            if (!closed.get()) readerFailure = e instanceof UsbPairing.Rejected ? e.getMessage()
                    : "Conexão USB encerrada: " + (e.getMessage() == null ? e.getClass().getSimpleName() : e.getMessage());
        } catch (GeneralSecurityException e) {
            if (!closed.get()) readerFailure = "Pareamento indisponível: " + e.getClass().getSimpleName();
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        } finally {
            if (code != null) Arrays.fill(code, (byte) 0);
            connection = null;
            if (!closed.get()) {
                try {
                    packets.put(END);
                } catch (InterruptedException e) {
                    Thread.currentThread().interrupt();
                }
            }
        }
    }

    /** The new pair is saved only after the host's HELLO proved the enrolment completed. */
    private static final class Pending {
        final UsbPairing.Enrolled enrolled;

        Pending(UsbPairing.Enrolled enrolled) {
            this.enrolled = enrolled;
        }

        void commit(PairingVault vault) {
            if (enrolled == null) return;
            if (vault != null) vault.save(enrolled.id, enrolled.key);
            enrolled.wipe();
        }
    }

    private Pending handshake(Socket socket, DataInputStream in, boolean legacy)
            throws IOException, GeneralSecurityException {
        java.io.OutputStream out = socket.getOutputStream();
        if (legacy) {  // old host: the 8 typed digits, as before
            out.write(code);
            out.flush();
            sessionToken = code.clone();
            return new Pending(null);
        }
        if (code != null) {
            byte[] previous = vault == null ? null : vault.id();
            UsbPairing.Enrolled enrolled = UsbPairing.enroll(in, out, code,
                    previous == null ? new byte[UsbPairing.ID] : previous, random);
            sessionToken = enrolled.session.clone();
            return new Pending(enrolled);
        }
        byte[] id = vault == null ? null : vault.id();
        if (id == null) throw new UsbPairing.Rejected();
        sessionToken = UsbPairing.authenticate(in, out, id, vault.keyMac(), random);
        return new Pending(null);
    }

    private void readStream(Socket socket, DataInputStream in) throws IOException, InterruptedException {
        long nextSeq = 1;
        long previousPts = -1;
        while (!closed.get()) {
            int length = in.readInt();
            long seq = in.readLong();
            long pts = in.readLong();
            if (seq != nextSeq) throw new IOException("sequência de quadros inválida");
            if (length == 0 && pts == 0) return;
            if (length <= 0 || length > MAX_AU || pts <= previousPts) {
                throw new IOException("tamanho ou PTS do pacote H.264 inválido");
            }
            byte[] data = new byte[length];
            in.readFully(data);
            if (nextSeq == 1) socket.setSoTimeout(0);
            metrics.received(seq);
            packets.put(new Packet(data, seq, pts));
            nextSeq++;
            previousPts = pts;
        }
    }

    private void decode() throws Exception {
        Packet next = null;
        while (!closed.get() && next == null) {
            next = packets.poll(100, TimeUnit.MILLISECONDS);
        }
        if (next == null || next == END) return;
        UsbVideoMode negotiated = mode;
        if (negotiated == null) throw new IOException("HELLO USB não recebido");
        MediaFormat format = MediaFormat.createVideoFormat(MIME, negotiated.width, negotiated.height);
        format.setInteger(MediaFormat.KEY_FRAME_RATE, negotiated.fps);
        format.setInteger(MediaFormat.KEY_PROFILE, MediaCodecInfo.CodecProfileLevel.AVCProfileHigh);
        format.setInteger(MediaFormat.KEY_LEVEL, codecLevel(negotiated));
        format.setInteger(MediaFormat.KEY_MAX_INPUT_SIZE, MAX_AU);
        format.setByteBuffer("csd-0", ByteBuffer.wrap(parameterSet(next.data, 7)));
        format.setByteBuffer("csd-1", ByteBuffer.wrap(parameterSet(next.data, 8)));
        MediaCodecInfo decoder = pickDecoder(format, negotiated);
        listener.mode(this, negotiated);
        if (withAudio && !closed.get()) {
            UsbAudio playing = new UsbAudio(sessionToken, mediaClock);
            audio = playing;
            if (closed.get()) playing.close();
            mediaClock.start(next.pts, next.arrivalNs);
            new Thread(playing, "usb-aac-play").start();
        }
        MediaCodecInfo.CodecCapabilities capabilities = decoder.getCapabilitiesForType(MIME);
        if (capabilities.isFeatureSupported(MediaCodecInfo.CodecCapabilities.FEATURE_LowLatency)) {
            format.setInteger(MediaFormat.KEY_LOW_LATENCY, 1);
        }
        Log.i(TAG, "decoder=" + decoder.getName() + " formato=" + negotiated
                + ", baixa_latência=" + format.containsKey(MediaFormat.KEY_LOW_LATENCY));
        HandlerThread callbackThread = new HandlerThread("usb-h264-present");
        callbackThread.start();
        try {
            MediaCodec codec = MediaCodec.createByCodecName(decoder.getName());
            try {
                codec.configure(format, surface, null, 0);
                codec.setOnFrameRenderedListener(
                        (unused, pts, presentedNs) -> {
                            long seq = metrics.presented(pts, presentedNs);
                            if (seq != 0) {
                                Log.i(TAG + "Frame", "seq=" + seq + " ptsUs=" + pts + " surfaceNs=" + presentedNs);
                            }
                        },
                        new Handler(callbackThread.getLooper()));
                codec.start();
                decodePackets(codec, next);
            } finally {
                codec.release();
            }
        } finally {
            callbackThread.quitSafely();
            callbackThread.join(1000);
        }
    }

    private void decodePackets(MediaCodec codec, Packet next) throws Exception {
        MediaCodec.BufferInfo info = new MediaCodec.BufferInfo();
        long reportAt = System.nanoTime();
        long eosDeadline = Long.MAX_VALUE;
        while (!closed.get()) {
            if (next == null) next = packets.poll();
            if (eosDeadline == Long.MAX_VALUE && next != null) {
                int input = codec.dequeueInputBuffer(0);
                if (input >= 0) {
                    if (next != END) {
                        ByteBuffer buffer = codec.getInputBuffer(input);
                        if (buffer == null || buffer.capacity() < next.data.length) {
                            throw new IOException("buffer de entrada do decoder insuficiente");
                        }
                        buffer.clear();
                        buffer.put(next.data);
                        metrics.input(next);
                        codec.queueInputBuffer(input, 0, next.data.length, next.pts, 0);
                        next = null;
                    } else {
                        codec.queueInputBuffer(input, 0, 0, 0, MediaCodec.BUFFER_FLAG_END_OF_STREAM);
                        eosDeadline = System.nanoTime() + 3_000_000_000L;
                    }
                }
            }
            int output = codec.dequeueOutputBuffer(info, 2000);
            if (output >= 0) {
                boolean eos = (info.flags & MediaCodec.BUFFER_FLAG_END_OF_STREAM) != 0;
                if (info.size > 0) {
                    metrics.output();
                    long now = System.nanoTime();
                    long requested = mediaClock == null ? now : mediaClock.presentationTime(info.presentationTimeUs);
                    codec.releaseOutputBuffer(output, Math.max(now, requested));
                } else {
                    codec.releaseOutputBuffer(output, false);
                }
                if (eos) {
                    if (readerFailure == null) metrics.awaitPresentations(closed);
                    break;
                }
            }
            long now = System.nanoTime();
            if (now >= eosDeadline) throw new IOException("decoder não drenou após o fim do stream");
            if (now - reportAt >= 1_000_000_000L) {
                String summary = metrics.summary(now);
                Log.i(TAG, summary);
                listener.update(this, summary, false);
                reportAt = now;
            }
        }
    }

    private static int codecLevel(UsbVideoMode mode) throws IOException {
        switch (mode.levelIdc) {
            case 41: return MediaCodecInfo.CodecProfileLevel.AVCLevel41;
            case 42: return MediaCodecInfo.CodecProfileLevel.AVCLevel42;
            case 50: return MediaCodecInfo.CodecProfileLevel.AVCLevel5;
            case 51: return MediaCodecInfo.CodecProfileLevel.AVCLevel51;
            case 52: return MediaCodecInfo.CodecProfileLevel.AVCLevel52;
            default: throw new IOException("Nível AVC não suportado: " + mode.levelIdc);
        }
    }

    private static MediaCodecInfo pickDecoder(MediaFormat format, UsbVideoMode mode) throws IOException {
        for (MediaCodecInfo info : new MediaCodecList(MediaCodecList.REGULAR_CODECS).getCodecInfos()) {
            if (info.isEncoder() || !info.isHardwareAccelerated()) continue;
            for (String type : info.getSupportedTypes()) {
                if (!MIME.equalsIgnoreCase(type)) continue;
                try {
                    MediaCodecInfo.CodecCapabilities caps = info.getCapabilitiesForType(type);
                    MediaCodecInfo.VideoCapabilities video = caps.getVideoCapabilities();
                    if (video != null && caps.isFormatSupported(format)
                            && video.areSizeAndRateSupported(mode.width, mode.height, mode.fps)) {
                        return info;
                    }
                } catch (IllegalArgumentException unsupported) {
                    // A vendor codec rejecting this mode must not hide another decoder.
                    Log.w(TAG, "decoder recusou modo: " + info.getName());
                }
            }
        }
        throw new IOException("Modo USB não suportado pelo decoder AVC por hardware: " + mode);
    }

    private static byte[] parameterSet(byte[] au, int type) throws IOException {
        for (int start = startCode(au, 0); start >= 0; ) {
            int payload = start + (au[start + 2] == 1 ? 3 : 4);
            int end = startCode(au, payload);
            if (payload < au.length && (au[payload] & 31) == type) {
                int length = (end < 0 ? au.length : end) - payload;
                ByteBuffer config = ByteBuffer.allocate(4 + length);
                config.putInt(1);
                config.put(au, payload, length);
                return config.array();
            }
            start = end;
        }
        throw new IOException("SPS/PPS ausente no primeiro quadro");
    }

    private static int startCode(byte[] data, int from) {
        for (int i = from; i + 2 < data.length; i++) {
            if (data[i] == 0 && data[i + 1] == 0
                    && (data[i + 2] == 1 || (i + 3 < data.length && data[i + 2] == 0 && data[i + 3] == 1))) {
                return i;
            }
        }
        return -1;
    }

    private static final class Metrics {
        private static final int HISTORY = 256;
        private final long[] ptsHistory = new long[HISTORY];
        private final long[] arrivalHistory = new long[HISTORY];
        private long received, inputs, outputs, unique, repeats, unmatched, gaps, lastSeq;
        private long firstNs, lastNs, latencyTotal, latencySamples, worstGapNs, stalls;
        private long lastReported, lastReportNs;
        private boolean cleanCallbackDrain;

        synchronized void received(long seq) {
            received = seq;
        }

        synchronized void input(Packet packet) {
            int slot = (int) (packet.seq % HISTORY);
            ptsHistory[slot] = packet.pts;
            arrivalHistory[slot] = packet.arrivalNs;
            inputs = packet.seq;
        }

        synchronized void output() {
            outputs++;
        }

        synchronized long presented(long pts, long presentationNs) {
            long seq = 0;
            for (long id = inputs; id > Math.max(0, inputs - HISTORY); id--) {
                if (ptsHistory[(int) (id % HISTORY)] == pts) {
                    seq = id;
                    break;
                }
            }
            if (seq == 0) {
                unmatched++;
                return 0;
            }
            if (seq <= lastSeq) {
                repeats++;
                return 0;
            }
            gaps += seq - lastSeq - 1;
            lastSeq = seq;
            unique++;
            if (firstNs == 0) firstNs = presentationNs;
            if (lastNs != 0) {
                long gap = presentationNs - lastNs;
                worstGapNs = Math.max(worstGapNs, gap);
                if (gap > 100_000_000L) stalls++;
            }
            lastNs = presentationNs;
            long delay = presentationNs - arrivalHistory[(int) (seq % HISTORY)];
            if (delay >= 0) {
                latencyTotal += delay;
                latencySamples++;
            }
            notifyAll();
            return seq;
        }

        synchronized void awaitPresentations(AtomicBoolean closed) throws InterruptedException {
            long deadline = System.nanoTime() + 500_000_000L;
            while (unique < outputs && !closed.get()) {
                long remaining = deadline - System.nanoTime();
                if (remaining <= 0) break;
                TimeUnit.NANOSECONDS.timedWait(this, remaining);
            }
            cleanCallbackDrain = !closed.get() && unique == outputs;
        }

        synchronized String completeness() {
            if (cleanCallbackDrain && unique == inputs && inputs == received) return "contagem completa";
            return "contagem parcial (recebidos=" + received + ", enviados à Surface=" + outputs
                    + ", callbacks únicos=" + unique + ")";
        }

        synchronized String summary(long now) {
            double meanFps = lastNs > firstNs ? (unique - 1) * 1e9 / (lastNs - firstNs) : 0;
            double windowFps = lastReportNs > 0 ? (unique - lastReported) * 1e9 / (now - lastReportNs) : 0;
            lastReported = unique;
            lastReportNs = now;
            return String.format(Locale.ROOT,
                    "Surface únicos=%d média=%.2f/s janela=%.2f/s recebidos=%d entrada=%d saída=%d "
                    + "lacunas=%d repetidos=%d sem_id=%d pausas>100ms=%d pausa_máx=%.1fms "
                    + "desde_último=%.1fms chegada→Surface=%.2fms",
                    unique, meanFps, windowFps, received, inputs, outputs, gaps, repeats, unmatched,
                    stalls, worstGapNs / 1e6, lastNs > 0 ? (now - lastNs) / 1e6 : 0,
                    latencySamples > 0 ? latencyTotal / (1e6 * latencySamples) : 0);
        }
    }
}
