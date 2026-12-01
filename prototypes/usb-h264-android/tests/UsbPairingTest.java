package br.segundatela.usb;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.DataInputStream;
import java.io.EOFException;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.SecureRandom;
import java.util.Arrays;
import java.util.HashMap;
import java.util.Map;

/** JVM check of UsbPairing against the vectors shared with the Python host tests. */
public final class UsbPairingTest {
    private static Map<String, String> vectors;

    public static void main(String[] args) throws Exception {
        vectors = load(Path.of(args[0]));
        vectorsMatchJava();
        enrollProducesTheDocumentedBytes();
        enrollRejectsTamperedHostTag();
        enrollOldHostIsOnlyAnImmediateClose();
        authenticateMatchesVectors();
        authenticateRejectsWrongKeyAndTamperedProof();
        authenticateUnknownDeviceIsRejectedNotOldHost();
        oldHostThatResetsIsStillAnOldHost();
        System.out.println("UsbPairingTest ok");
    }

    private static Map<String, String> load(Path path) throws IOException {
        Map<String, String> out = new HashMap<>();
        for (String line : Files.readAllLines(path)) {
            if (line.isBlank() || line.startsWith("#")) continue;
            int eq = line.indexOf('=');
            out.put(line.substring(0, eq).trim(), line.substring(eq + 1).trim());
        }
        return out;
    }

    private static byte[] hex(String name) {
        String h = vectors.get(name);
        byte[] out = new byte[h.length() / 2];
        for (int i = 0; i < out.length; i++) out[i] = (byte) Integer.parseInt(h.substring(2 * i, 2 * i + 2), 16);
        return out;
    }

    private static byte[] cat(byte[]... parts) {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        for (byte[] p : parts) out.writeBytes(p);
        return out.toByteArray();
    }

    private static void eq(String what, byte[] expected, byte[] actual) {
        if (!Arrays.equals(expected, actual)) throw new AssertionError(what);
    }

    private static void check(boolean ok, String what) {
        if (!ok) throw new AssertionError(what);
    }

    /** Returns the fixed client nonce, then fails loudly if asked for more. */
    private static SecureRandom fixed(byte[] nonce) {
        return new SecureRandom() {
            @Override public void nextBytes(byte[] bytes) {
                if (bytes.length != nonce.length) throw new AssertionError("nonce size");
                System.arraycopy(nonce, 0, bytes, 0, bytes.length);
            }
        };
    }

    private static DataInputStream stream(byte[]... parts) {
        return new DataInputStream(new ByteArrayInputStream(cat(parts)));
    }

    private static void vectorsMatchJava() throws Exception {
        byte[] code = vectors.get("code").getBytes(StandardCharsets.US_ASCII);
        byte[] nc = hex("nc"), nh = hex("nh"), id = hex("id"), key = hex("key"), prev = hex("previous_id");
        eq("enroll proof", hex("enroll_client_proof"),
                UsbPairing.hmac(code, UsbPairing.input("STP1-enroll-c", nc, nh, prev)));
        byte[] pad = UsbPairing.hmac(code, UsbPairing.input("STP1-wrap", nc, nh, id));
        byte[] wrap = new byte[32];
        for (int i = 0; i < 32; i++) wrap[i] = (byte) (key[i] ^ pad[i]);
        eq("wrap", hex("wrap"), wrap);
        eq("host tag", hex("enroll_host_tag"), UsbPairing.hmac(code, UsbPairing.input("STP1-enroll-h", nc, nh, id, wrap)));
        eq("ack", hex("ack"), UsbPairing.hmac(key, UsbPairing.input("STP1-ack", id, nc, nh)));
        eq("auth c", hex("auth_client_proof"), UsbPairing.hmac(key, UsbPairing.input("STP1-auth-c", id, nc, nh)));
        eq("auth h", hex("auth_host_proof"), UsbPairing.hmac(key, UsbPairing.input("STP1-auth-h", id, nc, nh)));
        eq("session", hex("session"), UsbPairing.hmac(key, UsbPairing.input("STP1-session", nc, nh)));
    }

    private static void enrollProducesTheDocumentedBytes() throws Exception {
        byte[] code = vectors.get("code").getBytes(StandardCharsets.US_ASCII);
        ByteArrayOutputStream sent = new ByteArrayOutputStream();
        UsbPairing.Enrolled result = UsbPairing.enroll(
                stream(hex("nh"), hex("id"), hex("wrap"), hex("enroll_host_tag")), sent, code,
                hex("previous_id"), fixed(hex("nc")));
        eq("client bytes", cat(UsbPairing.header(1), hex("nc"), hex("previous_id"),
                hex("enroll_client_proof"), hex("ack")), sent.toByteArray());
        eq("id", hex("id"), result.id);
        eq("key", hex("key"), result.key);
        eq("session", hex("session"), result.session);
        result.wipe();
        check(result.key[0] == 0 && result.session[0] == 0, "wipe");
        byte[] text = sent.toByteArray();
        check(indexOf(text, code) < 0, "the code must never be sent");
        check(indexOf(text, hex("key")) < 0, "the key must never be sent");
    }

    private static void enrollRejectsTamperedHostTag() throws Exception {
        byte[] tag = hex("enroll_host_tag");
        tag[5] ^= 1;
        try {
            UsbPairing.enroll(stream(hex("nh"), hex("id"), hex("wrap"), tag), new ByteArrayOutputStream(),
                    vectors.get("code").getBytes(StandardCharsets.US_ASCII), new byte[16], fixed(hex("nc")));
            throw new AssertionError("tampered tag accepted");
        } catch (UsbPairing.OldHost e) {
            throw new AssertionError("a tampered tag is not an old host");
        } catch (IOException expected) {
            // refused
        }
    }

    private static void enrollOldHostIsOnlyAnImmediateClose() throws Exception {
        byte[] code = vectors.get("code").getBytes(StandardCharsets.US_ASCII);
        try {
            UsbPairing.enroll(stream(), new ByteArrayOutputStream(), code, new byte[16], fixed(hex("nc")));
            throw new AssertionError("empty reply must mean old host");
        } catch (UsbPairing.OldHost expected) {
            // immediate close, no byte: the caller may retry with the old flow
        }
        try {
            UsbPairing.enroll(stream(new byte[]{1, 2, 3}), new ByteArrayOutputStream(), code, new byte[16], fixed(hex("nc")));
            throw new AssertionError("truncated nonce accepted");
        } catch (UsbPairing.OldHost e) {
            throw new AssertionError("a partial reply is not an old host");
        } catch (EOFException expected) {
            // a host that sent bytes must never trigger the legacy fallback
        }
    }

    private static UsbPairing.KeyMac keyMac(byte[] key) {
        return input -> UsbPairing.hmac(key, input);
    }

    private static void authenticateMatchesVectors() throws Exception {
        ByteArrayOutputStream sent = new ByteArrayOutputStream();
        byte[] session = UsbPairing.authenticate(
                stream(new byte[]{1}, hex("nh"), hex("auth_host_proof")), sent, hex("id"),
                keyMac(hex("key")), fixed(hex("nc")));
        eq("client bytes", cat(UsbPairing.header(2), hex("id"), hex("nc"), hex("auth_client_proof")), sent.toByteArray());
        eq("session", hex("session"), session);
        check(indexOf(sent.toByteArray(), hex("key")) < 0, "the key must never be sent");
    }

    private static void authenticateRejectsWrongKeyAndTamperedProof() throws Exception {
        byte[] wrongKey = hex("key");
        wrongKey[0] ^= 1;
        try {
            UsbPairing.authenticate(stream(new byte[]{1}, hex("nh"), hex("auth_host_proof")),
                    new ByteArrayOutputStream(), hex("id"), keyMac(wrongKey), fixed(hex("nc")));
            throw new AssertionError("wrong key accepted");
        } catch (IOException expected) {
            // the host's proof does not verify under a different key
        }
        byte[] proof = hex("auth_host_proof");
        proof[31] ^= 0x80;
        try {
            UsbPairing.authenticate(stream(new byte[]{1}, hex("nh"), proof), new ByteArrayOutputStream(),
                    hex("id"), keyMac(hex("key")), fixed(hex("nc")));
            throw new AssertionError("forged host proof accepted");
        } catch (IOException expected) {
            // a fake listener cannot produce the host proof
        }
    }

    private static void authenticateUnknownDeviceIsRejectedNotOldHost() throws Exception {
        try {
            UsbPairing.authenticate(stream(new byte[]{0}), new ByteArrayOutputStream(), hex("id"),
                    keyMac(hex("key")), fixed(hex("nc")));
            throw new AssertionError("00 accepted");
        } catch (UsbPairing.Rejected expected) {
            // forgotten: the app asks for the code
        }
        try {
            UsbPairing.authenticate(stream(), new ByteArrayOutputStream(), hex("id"), keyMac(hex("key")), fixed(hex("nc")));
            throw new AssertionError("closed stream accepted");
        } catch (UsbPairing.OldHost e) {
            throw new AssertionError("AUTH never falls back to the old flow");
        } catch (EOFException expected) {
            // plain connection error
        }
    }

    private static int indexOf(byte[] haystack, byte[] needle) {
        outer:
        for (int i = 0; i + needle.length <= haystack.length; i++) {
            for (int j = 0; j < needle.length; j++) if (haystack[i + j] != needle[j]) continue outer;
            return i;
        }
        return -1;
    }

    /** A real old host: reads 8 bytes, closes with 32 unread, so the client sees a reset. */
    private static void oldHostThatResetsIsStillAnOldHost() throws Exception {
        try (java.net.ServerSocket server = new java.net.ServerSocket(0, 1, java.net.InetAddress.getLoopbackAddress())) {
            Thread host = new Thread(() -> {
                try (java.net.Socket peer = server.accept()) {
                    Thread.sleep(300);  // let all 40 client bytes arrive, so 32 stay unread on close
                    peer.getInputStream().readNBytes(8);
                    peer.setSoLinger(true, 0);  // the JDK shuts down instead of resetting; force the RST a C/Python close sends
                } catch (IOException | InterruptedException ignored) {
                    // the test only needs the close
                }
            });
            host.start();
            try (java.net.Socket client = new java.net.Socket(java.net.InetAddress.getLoopbackAddress(), server.getLocalPort())) {
                client.setSoTimeout(3000);
                try {
                    UsbPairing.enroll(new DataInputStream(client.getInputStream()), client.getOutputStream(),
                            vectors.get("code").getBytes(StandardCharsets.US_ASCII), new byte[16], fixed(hex("nc")));
                    throw new AssertionError("old host accepted STP1");
                } catch (UsbPairing.OldHost expected) {
                    // reset or clean close before any byte: the app retries with the old code flow
                }
            }
            host.join();
        }
    }
}
