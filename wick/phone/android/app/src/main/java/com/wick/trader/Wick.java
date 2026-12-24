package com.wick.trader;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.util.Log;

import com.chaquo.python.PyObject;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

import org.json.JSONException;
import org.json.JSONObject;

import java.nio.charset.StandardCharsets;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicInteger;

/** The trading program inside this app: the same Python as on a computer, see wick_companion/phone.py. */
public final class Wick {
    static final String RUNS = "runs", TRADES = "trades", TAG = "Wick";
    static final ExecutorService WORK = Executors.newCachedThreadPool();
    private static final AtomicInteger NOTE = new AtomicInteger((int) (System.currentTimeMillis() / 1000 % 1_000_000) + 100);
    private static PyObject phone;

    private Wick() {}

    /** Starts Python and the bots on the first call. It takes a moment, so never call it on the main thread. */
    private static synchronized PyObject phone(Context c) {
        if (phone == null) {
            Context app = c.getApplicationContext();
            if (!Python.isStarted()) Python.start(new AndroidPlatform(app));
            PyObject m = Python.getInstance().getModule("wick_companion.phone");
            m.callAttr("start", app.getFilesDir().getPath() + "/wick", "android", new Host(app));
            phone = m;
        }
        return phone;
    }

    static byte[] call(Context c, String what, String arg) {
        return phone(c).callAttr("call", what, arg).toJava(byte[].class);
    }

    static JSONObject ask(Context c, String what, String arg) {
        try {
            return new JSONObject(new String(call(c, what, arg), StandardCharsets.UTF_8));
        } catch (Exception e) {
            Log.e(TAG, what, e);
            return new JSONObject();
        }
    }

    static NotificationManager channels(Context c) {
        NotificationManager m = c.getSystemService(NotificationManager.class);
        NotificationChannel runs = new NotificationChannel(RUNS, "Wick is running", NotificationManager.IMPORTANCE_LOW);
        runs.setShowBadge(false);
        m.createNotificationChannel(runs);
        m.createNotificationChannel(new NotificationChannel(TRADES, "Trades", NotificationManager.IMPORTANCE_DEFAULT));
        return m;
    }

    static Notification.Builder note(Context c, String channel, String title, String text) {
        PendingIntent open = PendingIntent.getActivity(c, 0, new Intent(c, MainActivity.class), PendingIntent.FLAG_IMMUTABLE);
        // On the lock screen the phone's own setting for private content decides whether the text is shown
        return new Notification.Builder(c, channel).setSmallIcon(R.drawable.note).setContentTitle(title).setContentText(text)
                .setStyle(new Notification.BigTextStyle().bigText(text)).setContentIntent(open).setVisibility(Notification.VISIBILITY_PRIVATE);
    }

    /** What Python asks of the phone. */
    public static final class Host {
        private final Context c;
        private final KeyBox keys;

        Host(Context c) {
            this.c = c;
            this.keys = new KeyBox(c);
        }

        public String ask(String what, String arg) throws JSONException {
            JSONObject m = new JSONObject(arg), out = new JSONObject();
            try {
                switch (what) {
                    case "key_get" -> out.put("value", keys.get(m.getString("name")));
                    case "key_set" -> keys.set(m.getString("name"), m.getString("value"));
                    case "key_forget" -> keys.forget(m.getString("name"));
                    case "notify" -> channels(c).notify(NOTE.incrementAndGet(), note(c, TRADES, m.getString("title"), m.getString("text")).setAutoCancel(true).build());
                    case "begin" -> MainActivity.begin();
                    case "stay_on" -> MainActivity.stayOn(m.getBoolean("on"));
                    default -> out.put("error", "unknown");
                }
            } catch (Exception e) {
                Log.e(TAG, what + " " + e.getClass().getSimpleName());       // never the message: it could hold a key
                out.put("error", "failed");
            }
            return out.toString();
        }
    }
}
