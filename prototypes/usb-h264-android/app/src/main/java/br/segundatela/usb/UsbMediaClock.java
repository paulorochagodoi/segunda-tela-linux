package br.segundatela.usb;

/** Maps both host PTS streams to the same Android monotonic clock. */
final class UsbMediaClock {
    static final long BUFFER_NS = 150_000_000L;
    private long originNs;
    private boolean started;

    void start(long videoPtsUs, long arrivalNs) {
        originNs = arrivalNs + BUFFER_NS - videoPtsUs * 1000;
        started = true;
    }

    long presentationTime(long ptsUs) {
        if (!started) throw new IllegalStateException("Relógio USB sem o primeiro quadro");
        return originNs + ptsUs * 1000;
    }

    /** Signed PCM frames to insert or trim. Small differences are left to the buffer. */
    static int correctionFrames(long deltaNs, int rate) {
        if (Math.abs(deltaNs) <= 12_000_000L) return 0;
        long wanted = Math.round(deltaNs * (rate / 1_000_000_000.0));
        return (int) Math.max(-2L * 1024, Math.min(2L * 1024, wanted));
    }
}
