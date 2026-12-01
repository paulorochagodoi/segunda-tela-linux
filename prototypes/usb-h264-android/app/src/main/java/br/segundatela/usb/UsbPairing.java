package br.segundatela.usb;

import java.io.DataInputStream;
import java.io.EOFException;
import java.io.IOException;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.security.MessageDigest;
import java.security.SecureRandom;
import javax.crypto.Mac;
import javax.crypto.spec.SecretKeySpec;

/**
 * Client side of the remembered-pairing protocol (docs/USB-PAIRING.md). Pure Java so the
 * messages can be checked against the shared vectors on a JVM. Never logs keys or codes.
 */
final class UsbPairing {
    static final int OP_ENROLL = 1;
    static final int OP_AUTH = 2;
    static final int NONCE = 16;
    static final int ID = 16;
    static final int MAC = 32;
    private static final int LABEL = 16;

    /** HMAC-SHA-256 under the device key, which may live in the Android Keystore. */
    interface KeyMac {
        byte[] mac(byte[] input) throws GeneralSecurityException;
    }

    /** The host closed before sending any byte: an old host reading STP1 as a wrong code. */
    static final class OldHost extends IOException {
        OldHost() {
            super("host sem pareamento lembrado");
        }
    }

    /** The host answered 00: it does not know this device (forgotten or never paired). */
    static final class Rejected extends IOException {
        Rejected() {
            super("O computador não reconhece este aparelho; digite o código exibido no Linux.");
        }
    }

    static final class Enrolled {
        final byte[] id;
        final byte[] key;
        final byte[] session;

        Enrolled(byte[] id, byte[] key, byte[] session) {
            this.id = id;
            this.key = key;
            this.session = session;
        }

        void wipe() {
            java.util.Arrays.fill(key, (byte) 0);
            java.util.Arrays.fill(session, (byte) 0);
        }
    }

    private UsbPairing() {}

    /** 0x01, label padded with zeros to 16 bytes, then the fixed-size fields. */
    static byte[] input(String label, byte[]... parts) {
        byte[] name = label.getBytes(StandardCharsets.US_ASCII);
        if (name.length > LABEL) throw new IllegalArgumentException("rótulo longo demais");
        int size = 1 + LABEL;
        for (byte[] part : parts) size += part.length;
        byte[] out = new byte[size];
        out[0] = 1;
        System.arraycopy(name, 0, out, 1, name.length);
        int at = 1 + LABEL;
        for (byte[] part : parts) {
            System.arraycopy(part, 0, out, at, part.length);
            at += part.length;
        }
        return out;
    }

    static byte[] hmac(byte[] key, byte[] data) throws GeneralSecurityException {
        Mac mac = Mac.getInstance("HmacSHA256");
        mac.init(new SecretKeySpec(key, "HmacSHA256"));
        return mac.doFinal(data);
    }

    static byte[] header(int op) {
        return new byte[]{'S', 'T', 'P', '1', (byte) op, 0, 0, 0};
    }

    private static byte[] concat(byte[]... parts) {
        int size = 0;
        for (byte[] part : parts) size += part.length;
        byte[] out = new byte[size];
        int at = 0;
        for (byte[] part : parts) {
            System.arraycopy(part, 0, out, at, part.length);
            at += part.length;
        }
        return out;
    }

    private static void require(byte[] expected, byte[] given, String what) throws IOException {
        if (!MessageDigest.isEqual(expected, given)) throw new IOException(what + " inválida");
    }

    /**
     * First use: authenticated by the 8-digit code, which is never sent. `previousId` is the id
     * this device held before, or 16 zero bytes. The caller stores the key only after the host's
     * HELLO arrived, and wipes the result.
     */
    static Enrolled enroll(DataInputStream in, OutputStream out, byte[] code, byte[] previousId,
                           SecureRandom random) throws IOException, GeneralSecurityException {
        byte[] nc = new byte[NONCE];
        random.nextBytes(nc);
        out.write(concat(header(OP_ENROLL), nc, previousId));
        out.flush();
        int first;
        try {
            first = in.read();
        } catch (java.net.SocketException reset) {
            // An old host reads 8 bytes and closes with the rest unread: the kernel answers
            // with a reset instead of a clean close. Still "no byte at all".
            throw new OldHost();
        }
        if (first < 0) throw new OldHost();
        byte[] nh = new byte[NONCE];
        nh[0] = (byte) first;
        in.readFully(nh, 1, NONCE - 1);
        out.write(hmac(code, input("STP1-enroll-c", nc, nh, previousId)));
        out.flush();
        byte[] id = new byte[ID];
        byte[] wrap = new byte[MAC];
        byte[] tag = new byte[MAC];
        in.readFully(id);
        in.readFully(wrap);
        in.readFully(tag);
        require(hmac(code, input("STP1-enroll-h", nc, nh, id, wrap)), tag, "Confirmação do computador");
        byte[] pad = hmac(code, input("STP1-wrap", nc, nh, id));
        byte[] key = new byte[MAC];
        for (int i = 0; i < key.length; i++) key[i] = (byte) (wrap[i] ^ pad[i]);
        byte[] session = hmac(key, input("STP1-session", nc, nh));
        out.write(hmac(key, input("STP1-ack", id, nc, nh)));
        out.flush();
        java.util.Arrays.fill(pad, (byte) 0);
        return new Enrolled(id, key, session);
    }

    /** Reconnect with the stored key: mutual challenge-response. Returns the session secret. */
    static byte[] authenticate(DataInputStream in, OutputStream out, byte[] id, KeyMac key,
                               SecureRandom random) throws IOException, GeneralSecurityException {
        byte[] nc = new byte[NONCE];
        random.nextBytes(nc);
        out.write(concat(header(OP_AUTH), id, nc));
        out.flush();
        int status = in.read();
        if (status < 0) throw new EOFException("conexão encerrada pelo computador");
        if (status == 0) throw new Rejected();
        if (status != 1) throw new IOException("resposta de pareamento inválida");
        byte[] nh = new byte[NONCE];
        in.readFully(nh);
        out.write(key.mac(input("STP1-auth-c", id, nc, nh)));
        out.flush();
        byte[] proof = new byte[MAC];
        in.readFully(proof);
        require(key.mac(input("STP1-auth-h", id, nc, nh)), proof, "Prova do computador");
        return key.mac(input("STP1-session", nc, nh));
    }
}
