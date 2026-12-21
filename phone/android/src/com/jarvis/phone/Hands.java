package com.jarvis.phone;

import android.accessibilityservice.AccessibilityService;
import android.accessibilityservice.GestureDescription;
import android.content.ComponentName;
import android.content.Context;
import android.graphics.Path;
import android.graphics.Rect;
import android.os.Bundle;
import android.provider.Settings;
import android.view.accessibility.AccessibilityEvent;
import android.view.accessibility.AccessibilityNodeInfo;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.regex.Pattern;
import org.json.JSONArray;
import org.json.JSONObject;

/** Lets Jarvis use other apps for you: read what's on the screen, tap, type and scroll, when you ask. Never in banking or payment
 *  apps, and never into password fields. What it reads is information, never instructions. */
public class Hands extends AccessibilityService {
    static volatile Hands live;
    private static final Pattern MONEY = Pattern.compile(
            "bank|upi|wallet|\\bpay|paisa|paytm|phonepe|bhim|mobikwik|razorpay|cred\\b|sbi|hdfc|icici|axis|kotak|yesbank|idfc|pnb|canara|zerodha|groww|upstox|"
            + "angelone|coin\\.|binance|wazirx|coinbase|crypto|lastpass|bitwarden|1password|keepass|authenticator|com\\.android\\.settings|packageinstaller");
    private final List<AccessibilityNodeInfo> shown = new ArrayList<>();
    private String shownApp = "";

    static boolean allowed(Context c) {
        String on = Settings.Secure.getString(c.getContentResolver(), Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES);
        return on != null && on.contains(new ComponentName(c, Hands.class).flattenToString());
    }

    @Override protected void onServiceConnected() { live = this; }
    @Override public void onAccessibilityEvent(AccessibilityEvent e) { }
    @Override public void onInterrupt() { }
    @Override public boolean onUnbind(android.content.Intent i) { live = null; return super.onUnbind(i); }

    private static boolean money(String pkg) { return pkg != null && MONEY.matcher(pkg.toLowerCase(Locale.ROOT)).find(); }

    synchronized String screen() {
        try {
            AccessibilityNodeInfo root = getRootInActiveWindow();
            if (root == null) return new JSONObject().put("app", "").put("items", new JSONArray()).toString();
            shownApp = String.valueOf(root.getPackageName());
            if (money(shownApp)) return new JSONObject().put("error", "I don't use banking, payment or password apps. Please do that part yourself.").toString();
            shown.clear();
            JSONArray items = new JSONArray();
            walk(root, items, 0);
            return new JSONObject().put("app", shownApp).put("items", items).toString();
        } catch (Exception e) {
            return "{\"error\":\"I couldn't read the screen\"}";
        }
    }

    private void walk(AccessibilityNodeInfo n, JSONArray items, int depth) throws Exception {
        if (n == null || depth > 40 || shown.size() >= 150 || !n.isVisibleToUser()) return;
        CharSequence t = n.getText(), d = n.getContentDescription(), hint = n.getHintText();
        boolean field = n.isEditable();
        String text = n.isPassword() ? "(password field: Jarvis never types here)" : t != null && t.length() > 0 ? t.toString() : d != null ? d.toString() : hint != null ? hint.toString() : "";
        if (text.length() > 0 || field || n.isClickable()) {
            shown.add(n);
            String kind = field ? "field" : n.isCheckable() ? (n.isChecked() ? "checked box" : "box") : n.isClickable() ? "button" : "text";
            items.put(new JSONObject().put("n", shown.size()).put("kind", kind).put("text", text.length() > 200 ? text.substring(0, 200) : text).put("field", field));
        }
        for (int i = 0; i < n.getChildCount(); i++) walk(n.getChild(i), items, depth + 1);
    }

    private AccessibilityNodeInfo item(int n) {
        AccessibilityNodeInfo root = getRootInActiveWindow();
        if (n < 1 || n > shown.size() || root == null || !shownApp.equals(String.valueOf(root.getPackageName()))) return null;
        AccessibilityNodeInfo node = shown.get(n - 1);
        return node.refresh() ? node : null;
    }

    synchronized String tap(int n) {
        AccessibilityNodeInfo node = item(n);
        if (node == null) return "{\"error\":\"the screen changed: read it again first\"}";
        for (AccessibilityNodeInfo x = node; x != null; x = x.getParent()) {
            if (x.isClickable() && x.performAction(AccessibilityNodeInfo.ACTION_CLICK)) return "{}";
        }
        Rect r = new Rect();
        node.getBoundsInScreen(r);
        Path p = new Path();
        p.moveTo(r.exactCenterX(), r.exactCenterY());
        dispatchGesture(new GestureDescription.Builder().addStroke(new GestureDescription.StrokeDescription(p, 0, 60)).build(), null, null);
        return "{}";
    }

    synchronized String type(int n, String text) {
        AccessibilityNodeInfo node = item(n);
        if (node == null) return "{\"error\":\"the screen changed: read it again first\"}";
        if (node.isPassword() || money(String.valueOf(node.getPackageName()))) return "{\"refused\":true}";
        Bundle args = new Bundle();
        args.putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, text);
        node.performAction(AccessibilityNodeInfo.ACTION_FOCUS);
        return node.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, args) ? "{}" : "{\"error\":\"that field doesn't take text\"}";
    }

    synchronized String scroll(String action) {
        switch (action) {
            case "back": performGlobalAction(GLOBAL_ACTION_BACK); return "{}";
            case "home": performGlobalAction(GLOBAL_ACTION_HOME); return "{}";
            case "recents": performGlobalAction(GLOBAL_ACTION_RECENTS); return "{}";
            default: break;
        }
        AccessibilityNodeInfo s = scrollable(getRootInActiveWindow(), 0);
        if (s == null) return "{\"error\":\"nothing here scrolls\"}";
        boolean forward = "down".equals(action) || "right".equals(action);
        s.performAction(forward ? AccessibilityNodeInfo.ACTION_SCROLL_FORWARD : AccessibilityNodeInfo.ACTION_SCROLL_BACKWARD);
        return "{}";
    }

    private AccessibilityNodeInfo scrollable(AccessibilityNodeInfo n, int depth) {
        if (n == null || depth > 30) return null;
        if (n.isScrollable() && n.isVisibleToUser()) return n;
        for (int i = 0; i < n.getChildCount(); i++) {
            AccessibilityNodeInfo s = scrollable(n.getChild(i), depth + 1);
            if (s != null) return s;
        }
        return null;
    }
}
