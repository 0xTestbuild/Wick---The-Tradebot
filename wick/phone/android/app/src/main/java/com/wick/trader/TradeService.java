package com.wick.trader;

import android.app.AlarmManager;
import android.app.Notification;
import android.app.PendingIntent;
import android.app.Service;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.os.BatteryManager;
import android.os.Build;
import android.os.IBinder;
import android.os.PowerManager;
import android.os.SystemClock;
import android.util.Log;

import org.json.JSONObject;

/**
 * Keeps Wick trading while its page is closed. Between two looks at the market the phone may sleep. Stops at a connected
 * platform rest there and do not need the phone.
 */
public final class TradeService extends Service {
    static final String SHOW = "show", BACK = "back", LOOK = "look", PAUSE = "pause", RESUME = "resume";
    private static final long EVERY = 10 * 60_000L, CHARGING = 60_000L, LONGEST = 45_000L;

    /** Android can forbid the start from the background. Then the alarm does the look itself. */
    static boolean go(Context c, String what) {
        try {
            c.startForegroundService(new Intent(c, TradeService.class).setAction(what));
            return true;
        } catch (IllegalStateException e) {
            Log.w(Wick.TAG, "no service for " + what);
            return false;
        }
    }

    @Override
    public IBinder onBind(Intent i) {
        return null;
    }

    @Override
    public int onStartCommand(Intent i, int flags, int id) {
        String what = i == null || i.getAction() == null ? LOOK : i.getAction();
        show("Wick", "Looking at the market", null);
        Wick.WORK.execute(() -> {
            JSONObject s = work(this, what);
            show(s.optString("title", "Wick"), s.optString("text", ""), s);
            if (!s.optBoolean("needed") && !MainActivity.front) {
                stopForeground(STOP_FOREGROUND_REMOVE);
                stopSelf(id);
            }
        });
        return START_STICKY;
    }

    /** One look with the phone kept awake, then the next alarm. */
    static JSONObject work(Context c, String what) {
        PowerManager.WakeLock w = c.getSystemService(PowerManager.class).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "wick:look");
        w.acquire(LONGEST);
        try {
            if (what.equals(PAUSE) || what.equals(RESUME)) Wick.ask(c, "do", "{\"action\": \"" + what + "\"}");
            JSONObject s = MainActivity.front || what.equals(SHOW) || what.equals(PAUSE) ? Wick.ask(c, "summary", "") : Wick.ask(c, what.equals(BACK) ? "back" : "look", "30");
            if (s.optBoolean("needed")) next(c);
            return s;
        } finally {
            if (w.isHeld()) w.release();
        }
    }

    private static void next(Context c) {
        boolean plug = c.getSystemService(BatteryManager.class).isCharging();
        PendingIntent p = PendingIntent.getBroadcast(c, 0, new Intent(c, Alarm.class), PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        c.getSystemService(AlarmManager.class).setAndAllowWhileIdle(AlarmManager.ELAPSED_REALTIME_WAKEUP, SystemClock.elapsedRealtime() + (plug ? CHARGING : EVERY), p);
    }

    private void show(String title, String text, JSONObject s) {
        Wick.channels(this);
        Notification.Builder b = Wick.note(this, Wick.RUNS, title, text).setOngoing(true).setOnlyAlertOnce(true);
        if (s != null) {
            String to = s.optBoolean("paused") ? RESUME : PAUSE;
            PendingIntent p = PendingIntent.getService(this, to.hashCode(), new Intent(this, TradeService.class).setAction(to), PendingIntent.FLAG_IMMUTABLE);
            b.addAction(new Notification.Action.Builder(null, to.equals(PAUSE) ? "Pause new trades" : "Resume", p).build());
        }
        if (Build.VERSION.SDK_INT >= 34) startForeground(1, b.build(), ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE);
        else startForeground(1, b.build());
    }

    /** Without the service there are only a few seconds, so a look here is shorter. */
    static void fromReceiver(BroadcastReceiver r, Context c) {
        if (go(c, LOOK)) return;
        BroadcastReceiver.PendingResult wait = r.goAsync();
        Wick.WORK.execute(() -> {
            try {
                if (Wick.ask(c, "look", "8").optBoolean("needed")) next(c);
            } finally {
                wait.finish();
            }
        });
    }
}
