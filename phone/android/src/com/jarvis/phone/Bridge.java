package com.jarvis.phone;

import android.Manifest;
import android.app.AlarmManager;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.pm.ResolveInfo;
import android.database.Cursor;
import android.hardware.camera2.CameraCharacteristics;
import android.hardware.camera2.CameraManager;
import android.location.Address;
import android.location.Geocoder;
import android.location.Location;
import android.location.LocationManager;
import android.media.AudioAttributes;
import android.media.AudioManager;
import android.media.Ringtone;
import android.media.RingtoneManager;
import android.net.Uri;
import android.os.BatteryManager;
import android.os.Build;
import android.os.PowerManager;
import android.os.VibrationEffect;
import android.os.Vibrator;
import android.provider.AlarmClock;
import android.provider.ContactsContract;
import android.provider.Settings;
import android.speech.tts.TextToSpeech;
import android.speech.tts.UtteranceProgressListener;
import android.telephony.SmsManager;
import android.view.KeyEvent;
import android.webkit.JavascriptInterface;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.util.List;
import java.util.Locale;
import org.json.JSONArray;
import org.json.JSONObject;

/** What the web app can ask of the phone (window.JarvisNative). Every action still passes Jarvis's gate in the web app first:
 *  it asks before sending, calling, paying, posting or deleting. Answers are JSON. */
public class Bridge {
    private final Main app;
    private final Context c;
    private TextToSpeech voice;
    private volatile boolean talking;
    private Ringtone ringing;

    Bridge(Main app) { this.app = app; this.c = app.getApplicationContext(); }

    static byte[] asset(Context c, String name) throws Exception {
        try (InputStream in = c.getAssets().open(name)) {
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] buf = new byte[8192];
            for (int n; (n = in.read(buf)) > 0; ) out.write(buf, 0, n);
            return out.toByteArray();
        }
    }

    private static String ok() { return "{}"; }
    private static String error(String words) { try { return new JSONObject().put("error", words).toString(); } catch (Exception e) { return "{}"; } }
    private static String needs(String what) { try { return new JSONObject().put("error", "permission").put("what", what).toString(); } catch (Exception e) { return "{}"; } }
    private boolean has(String p) { return c.checkSelfPermission(p) == PackageManager.PERMISSION_GRANTED; }

    // --- the page ------------------------------------------------------------------------------------------------------------

    @JavascriptInterface public void ready(String info) { app.pageReady(); }
    @JavascriptInterface public void done() { app.turnDone(); }
    /** The app is using the microphone or speaking: "Hey Jarvis" rests meanwhile. */
    @JavascriptInterface public void mic(String state) { Listen.paused = "on".equals(state); }

    // --- people, calls, messages ----------------------------------------------------------------------------------------------

    @JavascriptInterface public String contact(String who) {
        if (!has(Manifest.permission.READ_CONTACTS)) return needs("Contacts");
        String[] cols = {ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME, ContactsContract.CommonDataKinds.Phone.NUMBER};
        try (Cursor q = c.getContentResolver().query(ContactsContract.CommonDataKinds.Phone.CONTENT_URI, cols,
                ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME + " LIKE ?", new String[]{"%" + who.trim() + "%"},
                ContactsContract.CommonDataKinds.Phone.IS_SUPER_PRIMARY + " DESC")) {
            if (q != null && q.moveToFirst()) return new JSONObject().put("name", q.getString(0)).put("number", q.getString(1)).toString();
            return error("there's no " + who + " in your contacts");
        } catch (Exception e) { return error("I couldn't read your contacts"); }
    }

    @JavascriptInterface public String call(String number) {
        Intent i = new Intent(has(Manifest.permission.CALL_PHONE) ? Intent.ACTION_CALL : Intent.ACTION_DIAL, Uri.parse("tel:" + Uri.encode(number)));
        c.startActivity(i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        return ok();
    }

    @JavascriptInterface public String sms(String number, String text) {
        if (!has(Manifest.permission.SEND_SMS)) return needs("SMS");
        SmsManager sms = c.getSystemService(SmsManager.class);
        sms.sendMultipartTextMessage(number, null, sms.divideMessage(text), null, null);
        return ok();
    }

    @JavascriptInterface public String openUrl(String url) {
        try { c.startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)); return ok(); }
        catch (Exception e) { return error("no app on this phone opens that"); }
    }

    @JavascriptInterface public String copy(String text) {
        c.getSystemService(ClipboardManager.class).setPrimaryClip(ClipData.newPlainText("Jarvis", text));
        return ok();
    }

    // --- notifications --------------------------------------------------------------------------------------------------------

    @JavascriptInterface public String notifications(String app) {
        if (Notices.live == null) return needs("Notification access: Jarvis");
        try { return new JSONObject().put("items", Notices.live.recent(app)).toString(); } catch (Exception e) { return error("I couldn't read them"); }
    }

    @JavascriptInterface public String reply(String key, String text) {
        if (Notices.live == null) return needs("Notification access: Jarvis");
        return Notices.live.reply(key, text) ? ok() : error("that one can't be answered from its notification any more");
    }

    // --- clock, torch, sound --------------------------------------------------------------------------------------------------

    @JavascriptInterface public String alarm(String h, String m, String label) {
        try {
            c.startActivity(new Intent(AlarmClock.ACTION_SET_ALARM).putExtra(AlarmClock.EXTRA_HOUR, Integer.parseInt(h)).putExtra(AlarmClock.EXTRA_MINUTES, Integer.parseInt(m))
                    .putExtra(AlarmClock.EXTRA_MESSAGE, label).putExtra(AlarmClock.EXTRA_SKIP_UI, true).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            return ok();
        } catch (Exception e) { return error("the clock app didn't take it"); }
    }

    @JavascriptInterface public String timer(String seconds, String label) {
        try {
            c.startActivity(new Intent(AlarmClock.ACTION_SET_TIMER).putExtra(AlarmClock.EXTRA_LENGTH, Integer.parseInt(seconds)).putExtra(AlarmClock.EXTRA_MESSAGE, label)
                    .putExtra(AlarmClock.EXTRA_SKIP_UI, true).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            return ok();
        } catch (Exception e) { return error("the clock app didn't take it"); }
    }

    @JavascriptInterface public String torch(String on) {
        try {
            CameraManager cm = c.getSystemService(CameraManager.class);
            for (String id : cm.getCameraIdList()) {
                Boolean flash = cm.getCameraCharacteristics(id).get(CameraCharacteristics.FLASH_INFO_AVAILABLE);
                if (flash != null && flash) { cm.setTorchMode(id, Boolean.parseBoolean(on)); return ok(); }
            }
            return error("this phone has no torch");
        } catch (Exception e) { return error("the torch is busy"); }
    }

    @JavascriptInterface public String volume(String level, String change) {
        AudioManager am = c.getSystemService(AudioManager.class);
        int max = am.getStreamMaxVolume(AudioManager.STREAM_MUSIC), now = am.getStreamVolume(AudioManager.STREAM_MUSIC);
        int pct = Math.round(now * 100f / max);
        if (!level.isEmpty()) pct = Integer.parseInt(level.replaceAll("\\..*", ""));
        else if (!change.isEmpty()) pct += Integer.parseInt(change.replaceAll("\\..*", ""));
        pct = Math.max(0, Math.min(100, pct));
        if (!level.isEmpty() || !change.isEmpty()) am.setStreamVolume(AudioManager.STREAM_MUSIC, Math.round(pct * max / 100f), AudioManager.FLAG_SHOW_UI);
        try { return new JSONObject().put("level", pct).toString(); } catch (Exception e) { return ok(); }
    }

    @JavascriptInterface public String media(String action) {
        int key = "play".equals(action) ? KeyEvent.KEYCODE_MEDIA_PLAY : "pause".equals(action) ? KeyEvent.KEYCODE_MEDIA_PAUSE
                : "next".equals(action) ? KeyEvent.KEYCODE_MEDIA_NEXT : KeyEvent.KEYCODE_MEDIA_PREVIOUS;
        AudioManager am = c.getSystemService(AudioManager.class);
        am.dispatchMediaKeyEvent(new KeyEvent(KeyEvent.ACTION_DOWN, key));
        am.dispatchMediaKeyEvent(new KeyEvent(KeyEvent.ACTION_UP, key));
        return ok();
    }

    @JavascriptInterface public String status() {
        try {
            JSONObject out = new JSONObject();
            BatteryManager bm = c.getSystemService(BatteryManager.class);
            out.put("battery", bm.getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY)).put("charging", bm.isCharging());
            if (has(Manifest.permission.ACCESS_COARSE_LOCATION)) {
                LocationManager lm = c.getSystemService(LocationManager.class);
                Location best = null;
                for (String p : lm.getProviders(true)) {
                    Location l = lm.getLastKnownLocation(p);
                    if (l != null && (best == null || l.getTime() > best.getTime())) best = l;
                }
                if (best != null) {
                    out.put("lat", best.getLatitude()).put("lon", best.getLongitude());
                    try {
                        List<Address> a = new Geocoder(c, Locale.getDefault()).getFromLocation(best.getLatitude(), best.getLongitude(), 1);
                        if (a != null && !a.isEmpty()) out.put("place", a.get(0).getAddressLine(0));
                    } catch (Exception ignored) { }
                }
            }
            return out.toString();
        } catch (Exception e) { return error("I couldn't read the phone's state"); }
    }

    // --- other apps -------------------------------------------------------------------------------------------------------------

    @JavascriptInterface public String openApp(String name) {
        PackageManager pm = c.getPackageManager();
        List<ResolveInfo> apps = pm.queryIntentActivities(new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER), 0);
        String want = name.toLowerCase(Locale.ROOT).trim();
        ResolveInfo best = null;
        for (ResolveInfo r : apps) {
            String label = String.valueOf(r.loadLabel(pm)).toLowerCase(Locale.ROOT);
            if (label.equals(want)) { best = r; break; }
            if (best == null && (label.contains(want) || want.contains(label))) best = r;
        }
        if (best == null) return error("there's no app called " + name + " on this phone");
        c.startActivity(new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER)
                .setComponent(new ComponentName(best.activityInfo.packageName, best.activityInfo.name)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        return ok();
    }

    @JavascriptInterface public String screen() { return Hands.live == null ? needs("Accessibility: Jarvis") : Hands.live.screen(); }
    @JavascriptInterface public String tap(String n) { return Hands.live == null ? needs("Accessibility: Jarvis") : Hands.live.tap(Integer.parseInt(n)); }
    @JavascriptInterface public String type(String n, String text) { return Hands.live == null ? needs("Accessibility: Jarvis") : Hands.live.type(Integer.parseInt(n), text); }
    @JavascriptInterface public String scroll(String action) { return Hands.live == null ? needs("Accessibility: Jarvis") : Hands.live.scroll(action); }

    // --- the voice ---------------------------------------------------------------------------------------------------------------

    @JavascriptInterface public void speak(String text, String lang, String rate) {
        Listen.paused = true;
        talking = true;
        if (voice == null) {
            voice = new TextToSpeech(c, status -> say(text, lang, rate));
            voice.setOnUtteranceProgressListener(new UtteranceProgressListener() {
                @Override public void onStart(String id) { }
                @Override public void onDone(String id) { if (!voice.isSpeaking()) { talking = false; Listen.paused = false; } }
                @Override public void onError(String id) { talking = false; Listen.paused = false; }
            });
        } else say(text, lang, rate);
    }

    private void say(String text, String lang, String rate) {
        voice.setLanguage("hi".equals(lang) ? new Locale("hi", "IN") : new Locale("en", "IN"));
        try { voice.setSpeechRate(Float.parseFloat(rate)); } catch (Exception ignored) { }
        voice.speak(text, TextToSpeech.QUEUE_ADD, null, "j" + System.nanoTime());
    }

    @JavascriptInterface public boolean speaking() { return talking; }
    @JavascriptInterface public void stopSpeaking() { if (voice != null) voice.stop(); talking = false; Listen.paused = false; }

    @JavascriptInterface public void vibrate() {
        c.getSystemService(Vibrator.class).vibrate(VibrationEffect.createWaveform(new long[]{0, 300, 150, 300}, -1));
    }

    /** "Ring my phone": the alarm sound for 20 seconds, even if the phone is on silent. */
    @JavascriptInterface public void ring() {
        if (ringing != null) ringing.stop();
        ringing = RingtoneManager.getRingtone(c, RingtoneManager.getDefaultUri(RingtoneManager.TYPE_ALARM));
        if (ringing == null) return;
        ringing.setAudioAttributes(new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ALARM).build());
        ringing.play();
        new android.os.Handler(android.os.Looper.getMainLooper()).postDelayed(() -> { if (ringing != null) ringing.stop(); }, 20000);
    }

    // --- reminders that ring even when the app is closed ---------------------------------------------------------------------

    @JavascriptInterface public void remindAt(String id, String dueSeconds, String text) {
        Bells.set(c, id, (long) (Double.parseDouble(dueSeconds) * 1000), text);
    }

    @JavascriptInterface public void unremind(String id) { Bells.cancel(c, id); }

    // --- permissions ----------------------------------------------------------------------------------------------------------------

    @JavascriptInterface public String permissions() {
        JSONArray out = new JSONArray();
        try {
            add(out, "wake", "\"Hey Jarvis\" while other apps are open", Listen.wanted(c) && has(Manifest.permission.RECORD_AUDIO));
            add(out, "mic", "Microphone", has(Manifest.permission.RECORD_AUDIO));
            if (Build.VERSION.SDK_INT >= 33) add(out, "notify", "Show notifications (reminders, the laptop)", has(Manifest.permission.POST_NOTIFICATIONS));
            add(out, "overlay", "Display over other apps (to answer \"Hey Jarvis\" anywhere)", Settings.canDrawOverlays(c));
            add(out, "battery", "Not stopped by the battery saver", c.getSystemService(PowerManager.class).isIgnoringBatteryOptimizations(c.getPackageName()));
            add(out, "contacts", "Contacts (to call or message people by name)", has(Manifest.permission.READ_CONTACTS));
            add(out, "calls", "Phone calls", has(Manifest.permission.CALL_PHONE));
            add(out, "sms", "Send text messages", has(Manifest.permission.SEND_SMS));
            add(out, "location", "Location (weather, \"where am I\")", has(Manifest.permission.ACCESS_COARSE_LOCATION));
            add(out, "notices", "Notification access (read and answer messages)", Notices.allowed(c));
            add(out, "hands", "Accessibility (use other apps for you)", Hands.allowed(c));
            if (Build.VERSION.SDK_INT >= 31) add(out, "alarms", "Exact reminders", c.getSystemService(AlarmManager.class).canScheduleExactAlarms());
        } catch (Exception ignored) { }
        return out.toString();
    }

    private static void add(JSONArray a, String id, String label, boolean on) throws Exception { a.put(new JSONObject().put("id", id).put("label", label).put("on", on)); }

    @JavascriptInterface public void ask(String id) {
        app.runOnUiThread(() -> {
            String pkg = "package:" + c.getPackageName();
            switch (id) {
                case "wake": {
                    boolean now = !Listen.wanted(c);
                    c.getSharedPreferences("jarvis", 0).edit().putBoolean("wake", now).apply();
                    if (now && !has(Manifest.permission.RECORD_AUDIO)) app.requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, 21);
                    if (now) Listen.start(c); else Listen.stop(c);
                    app.js("window.jarvisRefresh && jarvisRefresh()");
                    break;
                }
                case "mic": app.requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, 21); break;
                case "notify": app.requestPermissions(new String[]{"android.permission.POST_NOTIFICATIONS"}, 22); break;
                case "contacts": app.requestPermissions(new String[]{Manifest.permission.READ_CONTACTS}, 23); break;
                case "calls": app.requestPermissions(new String[]{Manifest.permission.CALL_PHONE}, 24); break;
                case "sms": app.requestPermissions(new String[]{Manifest.permission.SEND_SMS}, 25); break;
                case "location": app.requestPermissions(new String[]{Manifest.permission.ACCESS_COARSE_LOCATION, Manifest.permission.ACCESS_FINE_LOCATION}, 26); break;
                case "overlay": open(new Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse(pkg))); break;
                case "battery": open(new Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse(pkg))); break;
                case "notices": open(new Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS)); break;
                case "hands": open(new Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS)); break;
                case "alarms": open(new Intent(Settings.ACTION_REQUEST_SCHEDULE_EXACT_ALARM, Uri.parse(pkg))); break;
                case "app": open(new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse(pkg))); break;
                default: break;
            }
        });
    }

    private void open(Intent i) {
        try { app.startActivity(i); } catch (Exception e) { app.startActivity(new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:" + c.getPackageName()))); }
    }

}
