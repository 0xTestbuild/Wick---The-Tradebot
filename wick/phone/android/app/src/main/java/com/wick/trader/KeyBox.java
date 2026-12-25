package com.wick.trader;

import android.content.Context;
import android.content.SharedPreferences;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;

import java.nio.charset.StandardCharsets;
import java.security.KeyStore;

import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;

/** The owner's platform keys, encrypted with a key that never leaves the phone's Android Keystore. */
final class KeyBox {
    private static final String STORE = "AndroidKeyStore", NAME = "wick", WAY = "AES/GCM/NoPadding";
    private final SharedPreferences box;

    KeyBox(Context c) {
        box = c.getSharedPreferences("keys", Context.MODE_PRIVATE);
    }

    private static synchronized SecretKey key() throws Exception {
        KeyStore s = KeyStore.getInstance(STORE);
        s.load(null);
        if (s.getKey(NAME, null) instanceof SecretKey k) return k;
        KeyGenerator g = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, STORE);
        g.init(new KeyGenParameterSpec.Builder(NAME, KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).setKeySize(256).build());
        return g.generateKey();
    }

    String get(String name) throws Exception {
        String v = box.getString(name, null);
        if (v == null) return null;
        String[] p = v.split(":");
        Cipher c = Cipher.getInstance(WAY);
        c.init(Cipher.DECRYPT_MODE, key(), new GCMParameterSpec(128, Base64.decode(p[0], Base64.NO_WRAP)));
        c.updateAAD(name.getBytes(StandardCharsets.UTF_8));
        return new String(c.doFinal(Base64.decode(p[1], Base64.NO_WRAP)), StandardCharsets.UTF_8);
    }

    void set(String name, String value) throws Exception {
        Cipher c = Cipher.getInstance(WAY);
        c.init(Cipher.ENCRYPT_MODE, key());
        c.updateAAD(name.getBytes(StandardCharsets.UTF_8));
        byte[] out = c.doFinal(value.getBytes(StandardCharsets.UTF_8));
        if (!box.edit().putString(name, Base64.encodeToString(c.getIV(), Base64.NO_WRAP) + ":" + Base64.encodeToString(out, Base64.NO_WRAP)).commit()) throw new IllegalStateException();
    }

    void forget(String name) {
        box.edit().remove(name).commit();
    }
}
