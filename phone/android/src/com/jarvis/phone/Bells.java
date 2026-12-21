package com.jarvis.phone;

import android.app.AlarmManager;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.media.AudioAttributes;
import android.media.RingtoneManager;
import android.os.Build;
import java.util.Map;

/** Reminders that ring even when the app is closed, and after the phone restarts. Also: after a restart, a note to tap so
 *  "Hey Jarvis" listens again (Android doesn't let an app switch the microphone on by itself at start-up). */
public class Bells extends BroadcastReceiver {
    private static SharedPreferences saved(Context c) { return c.getSharedPreferences("bells", 0); }

    private static PendingIntent intent(Context c, String id, String text) {
        Intent i = new Intent(c, Bells.class).setAction("com.jarvis.phone.BELL").putExtra("id", id).putExtra("text", text);
        return PendingIntent.getBroadcast(c, id.hashCode(), i, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
    }

    static void set(Context c, String id, long dueMs, String text) {
        if (dueMs < System.currentTimeMillis() - 60_000) return;
        saved(c).edit().putString(id, dueMs + "\n" + text).apply();
        AlarmManager am = c.getSystemService(AlarmManager.class);
        if (Build.VERSION.SDK_INT < 31 || am.canScheduleExactAlarms()) am.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, dueMs, intent(c, id, text));
        else am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, dueMs, intent(c, id, text));
    }

    static void cancel(Context c, String id) {
        String v = saved(c).getString(id, null);
        saved(c).edit().remove(id).apply();
        c.getSystemService(AlarmManager.class).cancel(intent(c, id, v == null ? "" : v.substring(v.indexOf('\n') + 1)));
    }

    @Override public void onReceive(Context c, Intent i) {
        String a = i.getAction();
        if (Intent.ACTION_BOOT_COMPLETED.equals(a) || Intent.ACTION_MY_PACKAGE_REPLACED.equals(a)) {
            for (Map.Entry<String, ?> e : saved(c).getAll().entrySet()) {
                String v = String.valueOf(e.getValue());
                set(c, e.getKey(), Long.parseLong(v.substring(0, v.indexOf('\n'))), v.substring(v.indexOf('\n') + 1));
            }
            if (Listen.wanted(c)) show(c, 9, "start", "Tap to start \"Hey Jarvis\"", "After a restart, Android needs one tap before Jarvis may listen.", false);
            return;
        }
        String id = i.getStringExtra("id"), text = i.getStringExtra("text");
        if (id == null) return;
        saved(c).edit().remove(id).apply();
        show(c, id.hashCode(), "bells", "Reminder", text, true);
    }

    private static void show(Context c, int n, String channel, String title, String text, boolean loud) {
        NotificationManager nm = c.getSystemService(NotificationManager.class);
        NotificationChannel ch = new NotificationChannel(channel, loud ? "Reminders" : "Start listening", loud ? NotificationManager.IMPORTANCE_HIGH : NotificationManager.IMPORTANCE_DEFAULT);
        if (loud) ch.setSound(RingtoneManager.getDefaultUri(RingtoneManager.TYPE_NOTIFICATION), new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_NOTIFICATION_EVENT).build());
        nm.createNotificationChannel(ch);
        PendingIntent open = PendingIntent.getActivity(c, n, new Intent(c, Main.class), PendingIntent.FLAG_IMMUTABLE);
        nm.notify(n, new Notification.Builder(c, channel).setSmallIcon(R.drawable.dot).setContentTitle(title).setContentText(text)
                .setStyle(new Notification.BigTextStyle().bigText(text)).setContentIntent(open).setAutoCancel(true).build());
    }
}
