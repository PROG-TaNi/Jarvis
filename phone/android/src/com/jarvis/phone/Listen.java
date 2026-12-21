package com.jarvis.phone;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.media.AudioFormat;
import android.media.AudioManager;
import android.media.AudioRecord;
import android.media.MediaRecorder;
import android.media.ToneGenerator;
import android.os.Build;
import android.os.IBinder;
import android.provider.Settings;
import android.util.Base64;
import android.util.Log;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;

/** Listens for "Hey Jarvis" while other apps are open, then records what you say and hands it to Jarvis. The sound is only
 *  checked on the phone, and only what comes after "Hey Jarvis" is sent to be turned into words. */
public class Listen extends Service implements Runnable {
    static final String CHANNEL = "listen", STOP = "com.jarvis.phone.STOP";
    static volatile boolean paused;   // while the app itself is listening or speaking
    static volatile Listen live;
    private volatile boolean running;
    private Thread worker;

    static boolean wanted(Context c) { return c.getSharedPreferences("jarvis", 0).getBoolean("wake", false); }

    static void start(Context c) {
        if (!wanted(c) || c.checkSelfPermission(android.Manifest.permission.RECORD_AUDIO) != 0) return;
        try { c.startForegroundService(new Intent(c, Listen.class)); } catch (Exception e) { Log.w("Jarvis", "listening not started: " + e); }
    }

    static void stop(Context c) { c.stopService(new Intent(c, Listen.class)); }

    @Override public int onStartCommand(Intent intent, int flags, int id) {
        if (intent != null && STOP.equals(intent.getAction())) {
            getSharedPreferences("jarvis", 0).edit().putBoolean("wake", false).apply();
            stopSelf();
            return START_NOT_STICKY;
        }
        NotificationManager nm = getSystemService(NotificationManager.class);
        nm.createNotificationChannel(new NotificationChannel(CHANNEL, "Listening for \"Hey Jarvis\"", NotificationManager.IMPORTANCE_MIN));
        PendingIntent open = PendingIntent.getActivity(this, 0, new Intent(this, Main.class), PendingIntent.FLAG_IMMUTABLE);
        PendingIntent stop = PendingIntent.getService(this, 1, new Intent(this, Listen.class).setAction(STOP), PendingIntent.FLAG_IMMUTABLE);
        Notification n = new Notification.Builder(this, CHANNEL).setSmallIcon(R.drawable.dot).setContentTitle("Say \"Hey Jarvis\"")
                .setContentText("Heard only on this phone. Tap to open Jarvis.").setContentIntent(open).setOngoing(true)
                .addAction(new Notification.Action.Builder(null, "Stop listening", stop).build()).build();
        try {
            if (Build.VERSION.SDK_INT >= 30) startForeground(7, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE);
            else startForeground(7, n);
        } catch (Exception e) {   // Android didn't allow it from here: the app has to be opened once
            Log.w("Jarvis", "not allowed to listen now: " + e);
            stopSelf();
            return START_NOT_STICKY;
        }
        if (worker == null) {
            running = true;
            live = this;
            worker = new Thread(this, "hey-jarvis");
            worker.setPriority(Thread.MIN_PRIORITY);
            worker.start();
        }
        return START_STICKY;
    }

    @Override public void run() {
        int size = Math.max(AudioRecord.getMinBufferSize(16000, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT), WakeWord.CHUNK * 4);
        AudioRecord mic = null;
        ToneGenerator beep = new ToneGenerator(AudioManager.STREAM_MUSIC, 60);
        try (WakeWord wake = new WakeWord(this)) {
            mic = new AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION, 16000, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, size);
            short[] chunk = new short[WakeWord.CHUNK];
            float threshold = getSharedPreferences("jarvis", 0).getFloat("threshold", 0.5f);
            boolean on = false;
            while (running) {
                if (paused) {   // the app has the microphone now
                    if (on) { mic.stop(); on = false; }
                    Thread.sleep(250);
                    continue;
                }
                if (!on) { mic.startRecording(); on = true; wake.reset(); }
                if (!fill(mic, chunk)) continue;
                if (wake.score(chunk) < threshold) continue;
                beep.startTone(ToneGenerator.TONE_PROP_ACK, 150);
                byte[] wav = command(mic);
                wake.reset();
                if (wav != null) hand(wav);
            }
        } catch (Exception e) {
            Log.w("Jarvis", "listening stopped: " + e);
            if (running) stopSelf();
        } finally {
            if (mic != null) { try { mic.stop(); } catch (Exception ignored) { } mic.release(); }
            beep.release();
        }
    }

    private boolean fill(AudioRecord mic, short[] chunk) {
        int got = 0;
        while (got < chunk.length && running) {
            int n = mic.read(chunk, got, chunk.length - got);
            if (n <= 0) return false;
            got += n;
        }
        return got == chunk.length;
    }

    /** What you say after "Hey Jarvis", until you stop talking. */
    private byte[] command(AudioRecord mic) {
        ByteArrayOutputStream pcm = new ByteArrayOutputStream();
        short[] chunk = new short[WakeWord.CHUNK];
        boolean spoke = false;
        double noise = 0.01;
        long start = System.currentTimeMillis(), quiet = 0;
        while (running) {
            if (!fill(mic, chunk)) break;
            double sum = 0;
            for (short s : chunk) { double v = s / 32768.0; sum += v * v; pcm.write(s & 0xff); pcm.write((s >> 8) & 0xff); }
            double rms = Math.sqrt(sum / chunk.length);
            long now = System.currentTimeMillis();
            if (!spoke) noise = noise * 0.9 + rms * 0.1;
            if (rms > Math.max(0.02, noise * 3)) { spoke = true; quiet = 0; } else if (spoke && quiet == 0) quiet = now;
            if ((spoke && quiet > 0 && now - quiet > 1100) || (!spoke && now - start > 6000) || now - start > 15000) break;
        }
        return spoke ? wav(pcm.toByteArray()) : null;
    }

    static byte[] wav(byte[] pcm) {
        java.nio.ByteBuffer b = java.nio.ByteBuffer.allocate(44 + pcm.length).order(java.nio.ByteOrder.LITTLE_ENDIAN);
        b.put("RIFF".getBytes()).putInt(36 + pcm.length).put("WAVEfmt ".getBytes()).putInt(16).putShort((short) 1).putShort((short) 1)
         .putInt(16000).putInt(32000).putShort((short) 2).putShort((short) 16).put("data".getBytes()).putInt(pcm.length).put(pcm);
        return b.array();
    }

    /** To Jarvis on the screen: straight away if the app is open, otherwise it comes up over the app you're in. */
    private void hand(byte[] wav) {
        String b64 = Base64.encodeToString(wav, Base64.NO_WRAP);
        Main m = Main.live;
        if (m != null && m.ready && m.inFront) { m.heard(b64); return; }
        try {
            File f = new File(getCacheDir(), "heard.wav");
            try (FileOutputStream out = new FileOutputStream(f)) { out.write(wav); }
            Intent i = new Intent(this, Main.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_REORDER_TO_FRONT).putExtra("heard", f.getPath());
            if (Settings.canDrawOverlays(this) || m != null) startActivity(i);
            else notifyTap(i);
        } catch (Exception e) {
            Log.w("Jarvis", "couldn't hand it over: " + e);
        }
    }

    private void notifyTap(Intent i) {
        NotificationManager nm = getSystemService(NotificationManager.class);
        nm.createNotificationChannel(new NotificationChannel("heard", "Jarvis heard you", NotificationManager.IMPORTANCE_HIGH));
        nm.notify(8, new Notification.Builder(this, "heard").setSmallIcon(R.drawable.dot).setContentTitle("Jarvis heard you")
                .setContentText("Tap for the answer. (Allow \"Display over other apps\" for Jarvis to answer by itself.)")
                .setContentIntent(PendingIntent.getActivity(this, 2, i, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT)).setAutoCancel(true).build());
    }

    @Override public void onDestroy() {
        running = false;
        live = null;
        if (worker != null) worker.interrupt();
        super.onDestroy();
    }

    @Override public IBinder onBind(Intent intent) { return null; }
}
