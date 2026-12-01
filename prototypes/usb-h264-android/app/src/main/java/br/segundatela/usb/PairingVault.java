package br.segundatela.usb;

import android.content.Context;
import android.content.SharedPreferences;
import android.security.keystore.KeyProperties;
import android.security.keystore.KeyProtection;
import android.util.Log;

import java.security.GeneralSecurityException;
import java.security.Key;
import java.security.KeyStore;
import javax.crypto.Mac;
import javax.crypto.SecretKey;
import javax.crypto.spec.SecretKeySpec;

/**
 * The device key lives in the Android Keystore as a non-extractable HMAC-SHA-256 key: the app
 * only asks for MACs. The id is not secret and sits in private preferences. A failed import
 * leaves the app unpaired, so it asks for the code each time.
 */
final class PairingVault {
    private static final String ALIAS = "segunda-tela-pair-v1";
    private static final String PREFS = "pairing";
    private static final String ID = "id";
    private final SharedPreferences prefs;

    PairingVault(Context context) {
        this.prefs = context.getApplicationContext().getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    private static KeyStore keyStore() throws GeneralSecurityException, java.io.IOException {
        KeyStore store = KeyStore.getInstance("AndroidKeyStore");
        store.load(null);
        return store;
    }

    /** The paired id, or null when unpaired (id and key must both exist). */
    byte[] id() {
        String hex = prefs.getString(ID, null);
        if (hex == null || hex.length() != 2 * UsbPairing.ID) return null;
        try {
            if (!keyStore().containsAlias(ALIAS)) return null;
        } catch (Exception e) {
            return null;
        }
        byte[] id = new byte[UsbPairing.ID];
        for (int i = 0; i < id.length; i++) {
            int hi = Character.digit(hex.charAt(2 * i), 16);
            int lo = Character.digit(hex.charAt(2 * i + 1), 16);
            if (hi < 0 || lo < 0) return null;
            id[i] = (byte) (hi << 4 | lo);
        }
        return id;
    }

    boolean paired() {
        return id() != null;
    }

    UsbPairing.KeyMac keyMac() throws GeneralSecurityException, java.io.IOException {
        Key key = keyStore().getKey(ALIAS, null);
        if (!(key instanceof SecretKey)) throw new GeneralSecurityException("chave de pareamento ausente");
        return input -> {
            Mac mac = Mac.getInstance("HmacSHA256");
            mac.init((SecretKey) key);
            return mac.doFinal(input);
        };
    }

    /** Replaces any previous pair. Call only after the host confirmed the new one. */
    @android.annotation.SuppressLint("ApplySharedPref")  // commit(): the pair must be durable before the session goes on
    boolean save(byte[] id, byte[] key) {
        try {
            // SecretKeySpec copies the array and cannot be destroyed: the plaintext key lives
            // until garbage collection. The Keystore copy is what the app uses from now on.
            SecretKeySpec spec = new SecretKeySpec(key, "HmacSHA256");
            keyStore().setEntry(ALIAS, new KeyStore.SecretKeyEntry(spec),
                    new KeyProtection.Builder(KeyProperties.PURPOSE_SIGN)
                            .setDigests(KeyProperties.DIGEST_SHA256).build());
            StringBuilder hex = new StringBuilder();
            for (byte b : id) hex.append(String.format("%02x", b & 0xff));
            return prefs.edit().putString(ID, hex.toString()).commit();
        } catch (Exception e) {
            Log.w(UsbReceiver.TAG, "pareamento não salvo: " + e.getClass().getSimpleName());
            clear();
            return false;
        }
    }

    @android.annotation.SuppressLint("ApplySharedPref")
    void clear() {
        prefs.edit().remove(ID).commit();
        try {
            KeyStore store = keyStore();
            if (store.containsAlias(ALIAS)) store.deleteEntry(ALIAS);
        } catch (Exception e) {
            Log.w(UsbReceiver.TAG, "chave de pareamento não removida: " + e.getClass().getSimpleName());
        }
    }
}
