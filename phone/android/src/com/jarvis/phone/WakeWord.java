package com.jarvis.phone;

import ai.onnxruntime.NodeInfo;
import ai.onnxruntime.OnnxTensor;
import ai.onnxruntime.OrtEnvironment;
import ai.onnxruntime.OrtSession;
import ai.onnxruntime.TensorInfo;
import android.content.Context;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.nio.FloatBuffer;
import java.util.Collections;
import java.util.Random;

/** "Hey Jarvis", heard on the phone itself: the same three openWakeWord models as on the laptop (audio/wakeword.py). Nothing leaves the phone. */
final class WakeWord implements AutoCloseable {
    static final int CHUNK = 1280;   // 80 ms at 16 kHz
    private static final int WINDOW = 76, WARMUP = 5;

    private final OrtEnvironment env = OrtEnvironment.getEnvironment();
    private final OrtSession mel, emb, clf;
    private final String clfIn;
    private final int steps;
    private final float[][] blank;
    private float[][] mels, feats;
    private short[] raw = new short[0];
    private int seen;

    WakeWord(Context c) throws Exception {
        OrtSession.SessionOptions o = new OrtSession.SessionOptions();
        o.setIntraOpNumThreads(1);
        o.setInterOpNumThreads(1);
        mel = env.createSession(read(c, "wakeword/melspectrogram.onnx"), o);
        emb = env.createSession(read(c, "wakeword/embedding_model.onnx"), o);
        clf = env.createSession(read(c, "wakeword/hey_jarvis.onnx"), o);
        clfIn = clf.getInputNames().iterator().next();
        NodeInfo in = clf.getInputInfo().get(clfIn);
        steps = (int) ((TensorInfo) in.getInfo()).getShape()[1];
        blank = background();
        reset();
    }

    private static byte[] read(Context c, String name) throws Exception {
        try (InputStream in = c.getAssets().open(name)) {
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] buf = new byte[65536];
            for (int n; (n = in.read(buf)) > 0; ) out.write(buf, 0, n);
            return out.toByteArray();
        }
    }

    private float[][] melspec(float[] samples) throws Exception {
        try (OnnxTensor t = OnnxTensor.createTensor(env, FloatBuffer.wrap(samples), new long[]{1, samples.length});
             OrtSession.Result r = mel.run(Collections.singletonMap("input", t))) {
            FloatBuffer fb = ((OnnxTensor) r.get(0)).getFloatBuffer();
            float[][] m = new float[fb.remaining() / 32][32];
            for (float[] row : m) for (int j = 0; j < 32; j++) row[j] = fb.get() / 10f + 2f;
            return m;
        }
    }

    private float[][] embed(float[][][] windows) throws Exception {
        FloatBuffer in = FloatBuffer.allocate(windows.length * WINDOW * 32);
        for (float[][] w : windows) for (float[] row : w) in.put(row);
        in.rewind();
        try (OnnxTensor t = OnnxTensor.createTensor(env, in, new long[]{windows.length, WINDOW, 32, 1});
             OrtSession.Result r = emb.run(Collections.singletonMap("input_1", t))) {
            FloatBuffer fb = ((OnnxTensor) r.get(0)).getFloatBuffer();
            int size = fb.remaining() / windows.length;
            float[][] out = new float[windows.length][size];
            for (float[] row : out) fb.get(row);
            return out;
        }
    }

    /** What "nothing yet" looks like: soft noise, worked out once so reset() is instant. */
    private float[][] background() throws Exception {
        Random rnd = new Random(0);
        float[] noise = new float[16000 * 3];
        for (int i = 0; i < noise.length; i++) noise[i] = rnd.nextInt(2000) - 1000;
        float[][] m = melspec(noise);
        int count = (m.length - WINDOW) / 8 + 1, first = Math.max(0, count - steps);
        float[][][] windows = new float[count - first][][];
        for (int k = first; k < count; k++) {
            float[][] w = new float[WINDOW][];
            for (int i = 0; i < WINDOW; i++) w[i] = m[k * 8 + i];
            windows[k - first] = w;
        }
        return embed(windows);
    }

    void reset() {
        raw = new short[0];
        mels = new float[WINDOW][32];
        for (float[] row : mels) java.util.Arrays.fill(row, 1f);
        feats = new float[blank.length][];
        for (int i = 0; i < blank.length; i++) feats[i] = blank[i].clone();
        seen = 0;
    }

    /** The next 80 ms; returns 0..1. */
    float score(short[] chunk) throws Exception {
        short[] all = new short[raw.length + chunk.length];
        System.arraycopy(raw, 0, all, 0, raw.length);
        System.arraycopy(chunk, 0, all, raw.length, chunk.length);
        raw = java.util.Arrays.copyOfRange(all, Math.max(0, all.length - 480), all.length);   // 30 ms of overlap for the next step
        float[] f = new float[all.length];
        for (int i = 0; i < all.length; i++) f[i] = all[i];
        float[][] fresh = melspec(f);
        float[][] joined = new float[WINDOW][];
        int keep = Math.max(0, WINDOW - fresh.length);
        System.arraycopy(mels, mels.length - keep, joined, 0, keep);
        System.arraycopy(fresh, Math.max(0, fresh.length - WINDOW), joined, keep, WINDOW - keep);
        mels = joined;
        float[] e = embed(new float[][][]{mels})[0];
        System.arraycopy(feats, 1, feats, 0, feats.length - 1);
        feats[feats.length - 1] = e;
        seen++;
        FloatBuffer in = FloatBuffer.allocate(steps * e.length);
        for (float[] row : feats) in.put(row);
        in.rewind();
        try (OnnxTensor t = OnnxTensor.createTensor(env, in, new long[]{1, steps, e.length});
             OrtSession.Result r = clf.run(Collections.singletonMap(clfIn, t))) {
            float s = ((OnnxTensor) r.get(0)).getFloatBuffer().get(0);
            return seen <= WARMUP ? 0f : s;
        }
    }

    @Override public void close() {
        for (OrtSession s : new OrtSession[]{mel, emb, clf}) try { s.close(); } catch (Exception ignored) { }
    }
}
