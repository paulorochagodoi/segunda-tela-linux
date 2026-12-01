package br.segundatela.usb;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.DataInputStream;
import java.io.DataOutputStream;
import java.io.IOException;
import java.util.Arrays;

/** Run on the local JVM, without Android, sockets, a GPU or a display. */
public final class UsbVideoModeTest {
    private static int checks;

    private static void check(boolean condition, String name) {
        checks++;
        if (!condition) throw new AssertionError(name);
    }

    private static DataInputStream hello(int magic, int width, int height, int fps) throws IOException {
        ByteArrayOutputStream bytes = new ByteArrayOutputStream();
        DataOutputStream out = new DataOutputStream(bytes);
        out.writeInt(magic);
        out.writeShort(width);
        out.writeShort(height);
        out.writeShort(fps);
        return new DataInputStream(new ByteArrayInputStream(bytes.toByteArray()));
    }

    private static void rejected(DataInputStream input, String message) throws Exception {
        try {
            UsbVideoMode.readHello(input);
            throw new AssertionError("accepted invalid HELLO");
        } catch (IOException expected) {
            check(expected.getMessage() != null && expected.getMessage().contains(message), "clear rejection");
        }
    }

    public static void main(String[] args) throws Exception {
        int[][] modes = {{1920, 1200, 60, 50}, {1920, 1080, 60, 42},
                         {2560, 1600, 60, 51}, {1280, 800, 60, 41},
                         {2160, 1856, 60, 51}, {1080, 928, 60, 41}, {2880, 1800, 60, 52}};
        for (int[] values : modes) {
            UsbVideoMode mode = UsbVideoMode.readHello(hello(0x53544831, values[0], values[1], values[2]));
            check(mode.width == values[0] && mode.height == values[1] && mode.fps == values[2], "wire dimensions");
            check(mode.levelIdc == values[3], "level table");
            check(mode.toString().contains("High " + values[3] / 10 + "." + values[3] % 10), "mode diagnostic");
            check(Arrays.equals(mode.fit(mode.width, mode.height), new int[]{mode.width, mode.height}), "native fill");
            for (int[] viewport : new int[][]{{2880, 1800}, {1920, 1080}, {800, 1280}, {1, 1}}) {
                int[] fit = mode.fit(viewport[0], viewport[1]);
                check(fit[0] <= viewport[0] && fit[1] <= viewport[1], "no crop");
                check(Math.abs((long) fit[0] * mode.height - (long) fit[1] * mode.width)
                        <= Math.max(mode.width, mode.height), "aspect within rounding pixel");
            }
        }
        check(UsbVideoMode.readHello(hello(0x53544831, 1920, 1200, 60)) == UsbVideoMode.DEFAULT, "legacy default unchanged");
        check(Arrays.equals(UsbVideoMode.DEFAULT.fit(2880, 1800), new int[]{2880, 1800}), "Tab S10 FE fill");
        check(Arrays.equals(UsbVideoMode.require(1920, 1080, 60).fit(2880, 1800), new int[]{2880, 1620}), "16:9 letterbox");
        check(Arrays.equals(UsbVideoMode.DEFAULT.fit(1920, 1080), new int[]{1728, 1080}), "16:10 pillarbox");
        check(Arrays.equals(UsbVideoMode.DEFAULT.fit(0, 0), new int[]{0, 0}), "zero viewport");
        check(Arrays.equals(UsbVideoMode.require(2160, 1856, 60).fit(1080, 928), new int[]{1080, 928}), "Fold half-size fill");
        rejected(hello(0x53544831, 1920, 1200, 59), "não suportado");
        rejected(hello(0x53544831, 1920, 1200, 0), "não suportado");
        rejected(hello(0x53544831, 3840, 2160, 60), "não suportado");
        rejected(hello(0x53544831, 0, 1200, 60), "não suportado");
        rejected(hello(0x53544831, 1200, 1920, 60), "não suportado");
        rejected(hello(0x53544832, 1920, 1200, 60), "HELLO USB inválido");
        try {
            UsbVideoMode.readHello(new DataInputStream(new ByteArrayInputStream(new byte[]{0x53})));
            throw new AssertionError("accepted truncated HELLO");
        } catch (java.io.EOFException expected) {
            checks++;
        }
        System.out.println(checks + " mode/HELLO/layout checks passed (local JVM; no hardware)");
    }
}
