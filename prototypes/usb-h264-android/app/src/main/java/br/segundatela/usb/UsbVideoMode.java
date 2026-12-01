package br.segundatela.usb;

import java.io.DataInputStream;
import java.io.IOException;

/** Closed wire-mode table. Pure Java so negotiation and sizing can be tested off-device. */
final class UsbVideoMode {
    static final UsbVideoMode DEFAULT = new UsbVideoMode(1920, 1200, 60, 50);
    final int width;
    final int height;
    final int fps;
    final int levelIdc;

    private UsbVideoMode(int width, int height, int fps, int levelIdc) {
        this.width = width;
        this.height = height;
        this.fps = fps;
        this.levelIdc = levelIdc;
    }

    static UsbVideoMode require(int width, int height, int fps) throws IOException {
        if (fps == 60) {
            if (width == 1920 && height == 1200) return DEFAULT;
            if (width == 1920 && height == 1080) return new UsbVideoMode(width, height, fps, 42);
            if (width == 2560 && height == 1600) return new UsbVideoMode(width, height, fps, 51);
            if (width == 1280 && height == 800) return new UsbVideoMode(width, height, fps, 41);
            if (width == 2160 && height == 1856) return new UsbVideoMode(width, height, fps, 51);
            if (width == 1080 && height == 928) return new UsbVideoMode(width, height, fps, 41);
            if (width == 2880 && height == 1800) return new UsbVideoMode(width, height, fps, 52);
        }
        throw new IOException("Modo USB não suportado: " + width + "x" + height + "@" + fps);
    }

    static UsbVideoMode readHello(DataInputStream input) throws IOException {
        if (input.readInt() != 0x53544831) throw new IOException("HELLO USB inválido (esperado STH1)");
        return require(input.readUnsignedShort(), input.readUnsignedShort(), input.readUnsignedShort());
    }

    int[] fit(int availableWidth, int availableHeight) {
        if (availableWidth <= 0 || availableHeight <= 0) return new int[]{0, 0};
        long across = (long) availableWidth * height;
        long down = (long) availableHeight * width;
        // Allow at most one output pixel of aspect-ratio rounding.
        if (Math.abs(across - down) <= width) return new int[]{availableWidth, availableHeight};
        if (across > down) return new int[]{(int) ((long) availableHeight * width / height), availableHeight};
        return new int[]{availableWidth, (int) ((long) availableWidth * height / width)};
    }

    @Override public String toString() {
        return width + "x" + height + "@" + fps + " High " + levelIdc / 10 + "." + levelIdc % 10;
    }
}
