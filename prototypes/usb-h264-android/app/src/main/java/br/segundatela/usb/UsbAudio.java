package br.segundatela.usb;

import android.media.AudioAttributes;
import android.media.AudioFormat;
import android.media.AudioTimestamp;
import android.media.AudioTrack;
import android.media.MediaCodec;
import android.media.MediaFormat;
import android.util.Log;

import java.io.BufferedInputStream;
import java.io.DataInputStream;
import java.io.EOFException;
import java.io.IOException;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.nio.ByteBuffer;
import java.util.Arrays;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.locks.LockSupport;

final class UsbAudio implements Runnable {
    private static final String TAG = "SegundaTelaUsbAudio";
    private static final int PORT = 5902;
    private static final int RATE = 48000;
    private static final int CHANNELS = 2;
    private static final int MAX_AU = 8192;
    private static final int FRAME_BYTES = CHANNELS * 2;
    private static final long FRAME_NS = 1_000_000_000L;
    private final byte[] token;
    private final UsbMediaClock clock;
    private final AtomicBoolean closed = new AtomicBoolean();
    private volatile Socket connection;

    /** `token` is the 8-digit code (old host) or the 32-byte session secret of the pairing handshake. */
    UsbAudio(byte[] token, UsbMediaClock clock) {
        this.token = token.clone();
        this.clock = clock;
    }

    void close() {
        closed.set(true);
        Socket socket = connection;
        if (socket != null) {
            try {
                socket.close();
            } catch (IOException ignored) {
                // Socket close wakes the audio worker without affecting video.
            }
        }
    }

    @Override public void run() {
        try (Socket socket = new Socket()) {
            connection = socket;
            if (closed.get()) return;
            socket.connect(new InetSocketAddress("127.0.0.1", PORT), 1200);
            socket.setSoTimeout(1800);
            socket.getOutputStream().write(token);
            Arrays.fill(token, (byte) 0);
            DataInputStream in = new DataInputStream(new BufferedInputStream(socket.getInputStream()));
            if (in.readInt() != 0x53544131 || in.readInt() != RATE || in.readUnsignedByte() != CHANNELS) {
                throw new IOException("formato AAC não negociado");
            }
            receive(in);
        } catch (Exception e) {
            if (!closed.get()) Log.i(TAG, "áudio indisponível ou desconectado, vídeo segue", e);
        } finally {
            connection = null;
            Arrays.fill(token, (byte) 0);
        }
    }

    private void receive(DataInputStream in) throws Exception {
        MediaFormat format = MediaFormat.createAudioFormat(MediaFormat.MIMETYPE_AUDIO_AAC, RATE, CHANNELS);
        // MPEG-4 AudioSpecificConfig: AAC-LC, 48 kHz, dois canais, sem ADTS no transporte.
        format.setByteBuffer("csd-0", ByteBuffer.wrap(new byte[]{0x11, (byte) 0x90}));
        format.setInteger(MediaFormat.KEY_MAX_INPUT_SIZE, MAX_AU);
        MediaCodec codec = MediaCodec.createDecoderByType(MediaFormat.MIMETYPE_AUDIO_AAC);
        PcmSink sink = null;
        try {
            codec.configure(format, null, null, 0);
            codec.start();
            sink = new PcmSink();
            long expected = 1;
            long lastPts = -1;
            while (!closed.get()) {
                int length = in.readInt();
                long seq = in.readLong();
                long pts = in.readLong();
                if (seq != expected) throw new IOException("sequência AAC inválida");
                if (length == 0 && pts == 0) {
                    queue(codec, null, 0, sink);
                    long deadline = System.nanoTime() + 300_000_000L;
                    while (!closed.get() && System.nanoTime() < deadline && !drain(codec, sink, 4000)) {
                        // Finish buffers queued before EOS.
                    }
                    sink.awaitQueued();
                    return;
                }
                if (length <= 0 || length > MAX_AU || pts <= lastPts) {
                    throw new IOException("tamanho ou PTS AAC inválido");
                }
                byte[] data = new byte[length];
                in.readFully(data);
                queue(codec, data, pts, sink);
                drain(codec, sink, 4000);
                expected++;
                lastPts = pts;
            }
        } finally {
            try {
                if (sink != null) sink.close();
            } finally {
                codec.release();
            }
        }
    }

    private void queue(MediaCodec codec, byte[] data, long pts, PcmSink sink) throws IOException {
        long deadline = System.nanoTime() + 250_000_000L;
        while (!closed.get() && System.nanoTime() < deadline) {
            int index = codec.dequeueInputBuffer(2000);
            if (index >= 0) {
                if (data == null) {
                    codec.queueInputBuffer(index, 0, 0, 0, MediaCodec.BUFFER_FLAG_END_OF_STREAM);
                } else {
                    ByteBuffer buffer = codec.getInputBuffer(index);
                    if (buffer == null || buffer.capacity() < data.length) throw new IOException("buffer AAC insuficiente");
                    buffer.clear();
                    buffer.put(data);
                    codec.queueInputBuffer(index, 0, data.length, pts, 0);
                }
                return;
            }
            drain(codec, sink, 0);
        }
        throw new EOFException("entrada do decoder AAC deixou de avançar");
    }

    private boolean drain(MediaCodec codec, PcmSink sink, long timeoutUs) throws IOException {
        MediaCodec.BufferInfo info = new MediaCodec.BufferInfo();
        while (!closed.get()) {
            int index = codec.dequeueOutputBuffer(info, timeoutUs);
            timeoutUs = 0;
            if (index == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED) {
                MediaFormat format = codec.getOutputFormat();
                if (format.getInteger(MediaFormat.KEY_SAMPLE_RATE) != RATE
                        || format.getInteger(MediaFormat.KEY_CHANNEL_COUNT) != CHANNELS
                        || (format.containsKey(MediaFormat.KEY_PCM_ENCODING)
                            && format.getInteger(MediaFormat.KEY_PCM_ENCODING) != AudioFormat.ENCODING_PCM_16BIT)) {
                    throw new IOException("formato PCM inesperado");
                }
                continue;
            }
            if (index < 0) return false;
            try {
                if (info.size > 0) {
                    ByteBuffer pcm = codec.getOutputBuffer(index);
                    if (pcm == null) throw new IOException("decoder AAC não entregou PCM");
                    pcm.position(info.offset);
                    pcm.limit(info.offset + info.size);
                    sink.write(pcm, info.presentationTimeUs);
                }
            } finally {
                codec.releaseOutputBuffer(index, false);
            }
            if ((info.flags & MediaCodec.BUFFER_FLAG_END_OF_STREAM) != 0) return true;
        }
        return false;
    }

    private final class PcmSink implements AutoCloseable {
        private final AudioTrack track;
        private final AudioTimestamp timestamp = new AudioTimestamp();
        private final byte[] silence = new byte[2048 * FRAME_BYTES];
        private long framesWritten;
        private long nominalStartNs;
        private long inserted, trimmed, lastLogNs;

        PcmSink() throws IOException {
            int minimum = AudioTrack.getMinBufferSize(RATE, AudioFormat.CHANNEL_OUT_STEREO,
                    AudioFormat.ENCODING_PCM_16BIT);
            if (minimum <= 0) throw new IOException("buffer AudioTrack indisponível");
            track = new AudioTrack.Builder()
                    .setAudioAttributes(new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA)
                            .setContentType(AudioAttributes.CONTENT_TYPE_MUSIC).build())
                    .setAudioFormat(new AudioFormat.Builder().setSampleRate(RATE)
                            .setChannelMask(AudioFormat.CHANNEL_OUT_STEREO)
                            .setEncoding(AudioFormat.ENCODING_PCM_16BIT).build())
                    .setBufferSizeInBytes(Math.max(minimum, 4096 * FRAME_BYTES))
                    .setTransferMode(AudioTrack.MODE_STREAM)
                    .build();
            if (track.getState() != AudioTrack.STATE_INITIALIZED) {
                track.release();
                throw new IOException("AudioTrack indisponível");
            }
        }

        void write(ByteBuffer pcm, long pts) throws IOException {
            if (pcm.remaining() % FRAME_BYTES != 0) throw new IOException("PCM desalinhado");
            long targetNs = clock.presentationTime(pts);
            if (nominalStartNs == 0) {
                long now;
                while (!closed.get() && (now = System.nanoTime()) < targetNs) {
                    LockSupport.parkNanos(Math.min(targetNs - now, 5_000_000L));
                }
                if (closed.get()) return;
                nominalStartNs = System.nanoTime();
                track.play();
            }
            long now = System.nanoTime();
            boolean measured = track.getTimestamp(timestamp);
            long predicted = measured
                    ? timestamp.nanoTime + (framesWritten - timestamp.framePosition) * FRAME_NS / RATE
                    : nominalStartNs + framesWritten * FRAME_NS / RATE;
            int correction = UsbMediaClock.correctionFrames(targetNs - predicted, RATE);
            if (correction > 0) {
                writeBuffer(ByteBuffer.wrap(silence, 0, correction * FRAME_BYTES));
                inserted += correction;
            } else if (correction < 0) {
                int skip = Math.min(-correction, pcm.remaining() / FRAME_BYTES);
                pcm.position(pcm.position() + skip * FRAME_BYTES);
                trimmed += skip;
            }
            writeBuffer(pcm);
            if (now - lastLogNs >= FRAME_NS) {
                Log.i(TAG, "ptsUs=" + pts + " targetNs=" + targetNs + " predictedNs=" + predicted
                        + " timestamp=" + measured + " inserted=" + inserted + " trimmed=" + trimmed
                        + " underruns=" + track.getUnderrunCount());
                lastLogNs = now;
            }
        }

        private void writeBuffer(ByteBuffer data) throws IOException {
            long deadline = System.nanoTime() + 120_000_000L;
            while (data.hasRemaining() && !closed.get()) {
                int written = track.write(data, data.remaining(), AudioTrack.WRITE_NON_BLOCKING);
                if (written < 0 || written % FRAME_BYTES != 0 || System.nanoTime() >= deadline) {
                    throw new IOException("AudioTrack parou de aceitar PCM");
                }
                framesWritten += written / FRAME_BYTES;
                if (written == 0) LockSupport.parkNanos(2_000_000L);
            }
        }

        void awaitQueued() {
            long deadline = System.nanoTime() + 220_000_000L;
            while (!closed.get() && System.nanoTime() < deadline
                    && Integer.toUnsignedLong(track.getPlaybackHeadPosition()) < framesWritten) {
                LockSupport.parkNanos(2_000_000L);
            }
        }

        @Override public void close() {
            track.release();
        }
    }
}
