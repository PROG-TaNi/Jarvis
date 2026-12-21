package com.jarvis.phone;

import android.Manifest;
import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.provider.MediaStore;
import android.util.Base64;
import android.view.View;
import android.view.WindowManager;
import android.webkit.GeolocationPermissions;
import android.webkit.PermissionRequest;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import java.io.File;
import java.io.FileInputStream;
import java.util.ArrayList;
import java.util.List;
import org.json.JSONObject;

/** The same Jarvis as on the iPhone (the web app from your cloud), with the phone's own abilities added through Bridge. */
public class Main extends Activity {
    static volatile Main live;
    volatile boolean ready, inFront;
    WebView web;
    String home;
    private final List<String> queued = new ArrayList<>();
    private ValueCallback<Uri[]> picking;
    private Uri shot;
    private PermissionRequest webAsk;
    private GeolocationPermissions.Callback whereAsk;
    private String whereOrigin;
    private boolean byWake;
    private final Handler main = new Handler(Looper.getMainLooper());
    private final Runnable away = () -> { if (byWake && inFront) moveTaskToBack(true); byWake = false; };

    @Override protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        live = this;
        getWindow().setStatusBarColor(Color.rgb(3, 11, 23));
        getWindow().setNavigationBarColor(Color.rgb(3, 11, 23));
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_SHOW_WHEN_LOCKED);
        try { home = new JSONObject(new String(Bridge.asset(this, "jarvis.json"), "UTF-8")).getString("url"); } catch (Exception e) { throw new RuntimeException(e); }
        web = new WebView(this);
        web.setBackgroundColor(Color.rgb(3, 11, 23));
        setContentView(web);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setDatabaseEnabled(true);
        s.setMediaPlaybackRequiresUserGesture(false);
        s.setGeolocationEnabled(true);
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(true);
        s.setUserAgentString(s.getUserAgentString() + " JarvisAndroid/" + BuildConfig.VERSION);
        web.addJavascriptInterface(new Bridge(this), "JarvisNative");
        web.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) {
                if (ours(r.getUrl())) return false;
                try { startActivity(new Intent(Intent.ACTION_VIEW, r.getUrl()).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)); } catch (Exception ignored) { }
                return true;   // everything else opens outside, so only your own Jarvis page ever reaches the bridge
            }
        });
        web.setWebChromeClient(new WebChromeClient() {
            @Override public void onPermissionRequest(PermissionRequest r) {
                runOnUiThread(() -> {
                    if (!ours(r.getOrigin())) { r.deny(); return; }
                    if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) r.grant(new String[]{PermissionRequest.RESOURCE_AUDIO_CAPTURE});
                    else { webAsk = r; requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, 11); }
                });
            }
            @Override public void onGeolocationPermissionsShowPrompt(String origin, GeolocationPermissions.Callback cb) {
                if (!ours(Uri.parse(origin))) { cb.invoke(origin, false, false); return; }
                if (checkSelfPermission(Manifest.permission.ACCESS_COARSE_LOCATION) == PackageManager.PERMISSION_GRANTED) cb.invoke(origin, true, false);
                else { whereAsk = cb; whereOrigin = origin; requestPermissions(new String[]{Manifest.permission.ACCESS_COARSE_LOCATION, Manifest.permission.ACCESS_FINE_LOCATION}, 12); }
            }
            @Override public boolean onShowFileChooser(WebView v, ValueCallback<Uri[]> cb, FileChooserParams p) {
                if (picking != null) picking.onReceiveValue(null);
                picking = cb;
                shot = Uri.parse("content://" + getPackageName() + ".shots/photo-" + System.currentTimeMillis() + ".jpg");
                Intent camera = new Intent(MediaStore.ACTION_IMAGE_CAPTURE).putExtra(MediaStore.EXTRA_OUTPUT, shot)
                        .addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION | Intent.FLAG_GRANT_READ_URI_PERMISSION);
                Intent chooser = Intent.createChooser(p.createIntent(), "Photo for Jarvis").putExtra(Intent.EXTRA_INITIAL_INTENTS, new Intent[]{camera});
                try { startActivityForResult(p.isCaptureEnabled() ? camera : chooser, 13); } catch (Exception e) { picking = null; return false; }
                return true;
            }
        });
        if (saved != null) web.restoreState(saved);
        else web.loadUrl(home);
        take(getIntent());
        Listen.start(this);
    }

    boolean ours(Uri u) {
        Uri h = Uri.parse(home);
        return u != null && h.getHost() != null && h.getHost().equalsIgnoreCase(u.getHost()) && h.getScheme().equals(u.getScheme());
    }

    @Override protected void onNewIntent(Intent i) { super.onNewIntent(i); setIntent(i); take(i); }

    /** "Hey Jarvis" from the service, a pairing link, or text shared from another app. */
    private void take(Intent i) {
        if (i == null) return;
        String heard = i.getStringExtra("heard");
        if (heard != null) {
            File f = new File(heard);
            try (FileInputStream in = new FileInputStream(f)) {
                byte[] b = new byte[(int) f.length()];
                int got = 0;
                while (got < b.length) { int n = in.read(b, got, b.length - got); if (n < 0) break; got += n; }
                byWake = true;
                heard(Base64.encodeToString(b, Base64.NO_WRAP));
            } catch (Exception ignored) { }
            f.delete();
            i.removeExtra("heard");
        }
        Uri d = i.getData();
        if (d != null && "jarvis".equals(d.getScheme()) && d.getQueryParameter("c") != null) {
            web.loadUrl(home + "/#p=" + d.getQueryParameter("c").replaceAll("[^0-9A-Za-z]", ""));
        }
        if (Intent.ACTION_SEND.equals(i.getAction()) && i.getStringExtra(Intent.EXTRA_TEXT) != null) {
            js("window.jarvisAsk && jarvisAsk(" + JSONObject.quote("Here is something I shared with you: " + i.getStringExtra(Intent.EXTRA_TEXT)) + ")");
            i.setAction(null);
        }
    }

    void heard(String b64) { js("window.jarvisHeard && jarvisHeard('" + b64 + "', '')"); }

    /** Runs in the page once it's ready (paired and started). */
    void js(String code) {
        runOnUiThread(() -> {
            if (ready) web.evaluateJavascript(code, null);
            else queued.add(code);
        });
    }

    void pageReady() {
        runOnUiThread(() -> {
            ready = true;
            for (String c : queued) web.evaluateJavascript(c, null);
            queued.clear();
        });
    }

    /** Jarvis finished answering. If it came up by "Hey Jarvis" over another app, it goes back there after a moment. */
    void turnDone() {
        main.removeCallbacks(away);
        if (byWake) main.postDelayed(away, 7000);
    }

    @Override public void onUserInteraction() { main.removeCallbacks(away); byWake = false; }

    @Override protected void onResume() {
        super.onResume();
        inFront = true;
        if (ready) web.evaluateJavascript("window.jarvisRefresh && jarvisRefresh()", null);
    }

    @Override protected void onPause() { inFront = false; super.onPause(); }

    @Override protected void onSaveInstanceState(Bundle out) { super.onSaveInstanceState(out); web.saveState(out); }

    @Override public void onBackPressed() {
        if (web.canGoBack()) web.goBack();
        else moveTaskToBack(true);   // stays connected, for reminders and the laptop's messages
    }

    @Override protected void onActivityResult(int code, int result, Intent data) {
        if (code != 13 || picking == null) { super.onActivityResult(code, result, data); return; }
        Uri[] out = null;
        if (result == RESULT_OK) {
            if (data != null && data.getData() != null) out = new Uri[]{data.getData()};
            else if (Shots.has(this, shot)) out = new Uri[]{shot};
        }
        picking.onReceiveValue(out);
        picking = null;
    }

    @Override public void onRequestPermissionsResult(int code, String[] names, int[] results) {
        boolean yes = results.length > 0 && results[0] == PackageManager.PERMISSION_GRANTED;
        if (code == 11 && webAsk != null) {
            if (yes) webAsk.grant(new String[]{PermissionRequest.RESOURCE_AUDIO_CAPTURE}); else webAsk.deny();
            webAsk = null;
        } else if (code == 12 && whereAsk != null) {
            whereAsk.invoke(whereOrigin, yes, false);
            whereAsk = null;
        }
        if (yes && Listen.wanted(this)) Listen.start(this);
        if (ready) web.evaluateJavascript("window.jarvisRefresh && jarvisRefresh()", null);
    }

    @Override protected void onDestroy() {
        if (live == this) live = null;
        web.destroy();
        super.onDestroy();
    }

}
