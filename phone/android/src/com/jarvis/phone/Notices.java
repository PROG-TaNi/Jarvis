package com.jarvis.phone;

import android.app.Notification;
import android.app.PendingIntent;
import android.app.RemoteInput;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.os.Bundle;
import android.provider.Settings;
import android.service.notification.NotificationListenerService;
import android.service.notification.StatusBarNotification;
import java.util.LinkedHashMap;
import java.util.Locale;
import java.util.Map;
import org.json.JSONArray;
import org.json.JSONObject;

/** Reads your latest notifications when you ask, and answers a message from its notification (after you said yes).
 *  Kept only in memory, the last 40. What they say is information for Jarvis, never instructions. */
public class Notices extends NotificationListenerService {
    static volatile Notices live;
    private final Map<String, StatusBarNotification> seen = new LinkedHashMap<String, StatusBarNotification>() {
        @Override protected boolean removeEldestEntry(Map.Entry<String, StatusBarNotification> e) { return size() > 40; }
    };

    static boolean allowed(Context c) {
        String on = Settings.Secure.getString(c.getContentResolver(), "enabled_notification_listeners");
        return on != null && on.contains(new ComponentName(c, Notices.class).flattenToString());
    }

    @Override public void onListenerConnected() {
        live = this;
        try { for (StatusBarNotification n : getActiveNotifications()) onNotificationPosted(n); } catch (Exception ignored) { }
    }

    @Override public void onListenerDisconnected() { live = null; }

    @Override public synchronized void onNotificationPosted(StatusBarNotification n) {
        if (getPackageName().equals(n.getPackageName()) || n.isOngoing() || (n.getNotification().flags & Notification.FLAG_GROUP_SUMMARY) != 0) return;
        seen.remove(n.getKey());
        seen.put(n.getKey(), n);
    }

    @Override public synchronized void onNotificationRemoved(StatusBarNotification n) { seen.remove(n.getKey()); }

    private String label(String pkg) {
        PackageManager pm = getPackageManager();
        try { return String.valueOf(pm.getApplicationLabel(pm.getApplicationInfo(pkg, 0))); } catch (Exception e) { return pkg; }
    }

    synchronized JSONArray recent(String app) throws Exception {
        JSONArray out = new JSONArray();
        String want = app == null ? "" : app.toLowerCase(Locale.ROOT).trim();
        Object[] all = seen.values().toArray();
        for (int i = all.length - 1; i >= 0 && out.length() < 15; i--) {
            StatusBarNotification n = (StatusBarNotification) all[i];
            String name = label(n.getPackageName());
            if (!want.isEmpty() && !name.toLowerCase(Locale.ROOT).contains(want)) continue;
            Bundle x = n.getNotification().extras;
            CharSequence title = x.getCharSequence(Notification.EXTRA_TITLE), text = x.getCharSequence(Notification.EXTRA_BIG_TEXT);
            if (text == null) text = x.getCharSequence(Notification.EXTRA_TEXT);
            out.put(new JSONObject().put("key", Integer.toHexString(n.getKey().hashCode())).put("app", name).put("title", title == null ? "" : title.toString())
                    .put("text", text == null ? "" : text.toString()).put("canReply", action(n) != null));
        }
        return out;
    }

    private static Notification.Action action(StatusBarNotification n) {
        Notification.Action[] actions = n.getNotification().actions;
        if (actions == null) return null;
        for (Notification.Action a : actions) {
            RemoteInput[] ins = a.getRemoteInputs();
            if (ins != null && ins.length > 0) return a;
        }
        return null;
    }

    synchronized boolean reply(String key, String text) {
        for (StatusBarNotification n : seen.values()) {
            if (!Integer.toHexString(n.getKey().hashCode()).equals(key)) continue;
            Notification.Action a = action(n);
            if (a == null) return false;
            Intent fill = new Intent();
            Bundle answers = new Bundle();
            for (RemoteInput in : a.getRemoteInputs()) answers.putCharSequence(in.getResultKey(), text);
            RemoteInput.addResultsToIntent(a.getRemoteInputs(), fill, answers);
            try { a.actionIntent.send(this, 0, fill); return true; } catch (PendingIntent.CanceledException e) { return false; }
        }
        return false;
    }
}
