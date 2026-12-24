package com.wick.trader;

import android.Manifest;
import android.annotation.SuppressLint;
import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.res.Configuration;
import android.graphics.Insets;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.provider.Settings;
import android.view.View;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.view.WindowManager;
import android.webkit.JavascriptInterface;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;

import org.json.JSONObject;

import java.io.ByteArrayInputStream;
import java.lang.ref.WeakReference;
import java.nio.charset.StandardCharsets;
import java.util.Map;

/** Shows Wick's page. The page comes from inside the app and can load nothing from anywhere else. */
public final class MainActivity extends Activity {
    private static final String PAGE = "https://wick.invalid/";      // a name that can't exist on the internet
    private static final String RULES = "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'";
    private static WeakReference<MainActivity> now = new WeakReference<>(null);
    static volatile boolean front;
    private WebView web;
    private FrameLayout root;

    @SuppressLint("SetJavaScriptEnabled")
    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        now = new WeakReference<>(this);
        WebView.setWebContentsDebuggingEnabled(BuildConfig.DEBUG);
        web = new WebView(this);
        web.getSettings().setJavaScriptEnabled(true);
        web.getSettings().setAllowFileAccess(false);
        web.getSettings().setAllowContentAccess(false);
        web.addJavascriptInterface(new Page(), "WickPhone");
        web.setWebViewClient(new WebViewClient() {
            @Override
            public WebResourceResponse shouldInterceptRequest(WebView v, WebResourceRequest r) {
                String u = r.getUrl().toString();
                if (!u.startsWith(PAGE)) return nothing();
                String name = r.getUrl().getPath() == null || r.getUrl().getPath().equals("/") ? "index.html" : r.getUrl().getPath().substring(1);
                byte[] body = Wick.call(MainActivity.this, "page", name);
                if (body.length == 0) return nothing();
                String type = name.endsWith(".html") ? "text/html" : name.endsWith(".css") ? "text/css" : name.endsWith(".js") ? "text/javascript" : "image/svg+xml";
                return new WebResourceResponse(type, "utf-8", 200, "OK", Map.of("Content-Security-Policy", RULES, "Cache-Control", "no-store"), new ByteArrayInputStream(body));
            }

            @Override
            public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) {
                return true;                                         // this window never goes anywhere
            }
        });
        root = new FrameLayout(this);
        root.addView(web);
        setContentView(root);
        root.setOnApplyWindowInsetsListener((v, i) -> {
            if (Build.VERSION.SDK_INT >= 30) {
                Insets x = i.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout() | WindowInsets.Type.ime());
                v.setPadding(x.left, x.top, x.right, x.bottom);
                return WindowInsets.CONSUMED;
            }
            v.setPadding(i.getSystemWindowInsetLeft(), i.getSystemWindowInsetTop(), i.getSystemWindowInsetRight(), i.getSystemWindowInsetBottom());
            return i.consumeSystemWindowInsets();
        });
        colours();
        web.loadUrl(PAGE);
    }

    private static WebResourceResponse nothing() {
        return new WebResourceResponse("text/plain", "utf-8", 404, "Not found", Map.of(), new ByteArrayInputStream(new byte[0]));
    }

    private void colours() {
        root.setBackgroundColor(getColor(R.color.bar));
        web.setBackgroundColor(getColor(R.color.back));
        boolean light = (getResources().getConfiguration().uiMode & Configuration.UI_MODE_NIGHT_MASK) != Configuration.UI_MODE_NIGHT_YES;
        if (Build.VERSION.SDK_INT >= 30) {
            int bars = WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS | WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS;
            getWindow().getInsetsController().setSystemBarsAppearance(light ? bars : 0, bars);
        } else {
            root.setSystemUiVisibility(light ? View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR | View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR : 0);
        }
    }

    @Override
    public void onConfigurationChanged(Configuration c) {
        super.onConfigurationChanged(c);
        colours();
    }

    @Override
    protected void onStart() {
        super.onStart();
        front = true;
        web.onResume();
        Wick.WORK.execute(() -> {
            JSONObject s = Wick.ask(this, "summary", "");            // also starts the bots
            if (front) Wick.ask(this, "front", "");
            if (s.optBoolean("needed")) runOnUiThread(() -> { if (front) TradeService.go(this, TradeService.SHOW); });
        });
    }

    @Override
    protected void onStop() {
        front = false;
        web.onPause();
        TradeService.go(this, TradeService.BACK);
        super.onStop();
    }

    @Override
    protected void onDestroy() {
        web.destroy();
        super.onDestroy();
    }

    @SuppressLint("GestureBackNavigation")                          // switched off in the manifest, so this is still called
    @SuppressWarnings("deprecation")
    @Override
    public void onBackPressed() {
        web.evaluateJavascript("window.wickBack ? wickBack() : false", r -> { if (!"true".equals(r)) moveTaskToBack(true); });
    }

    /** The owner has chosen a bot: ask for notifications and start the service. */
    static void begin() {
        MainActivity a = now.get();
        if (a == null) return;
        a.runOnUiThread(() -> {
            if (Build.VERSION.SDK_INT >= 33 && a.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED)
                a.requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, 1);
            if (front) TradeService.go(a, TradeService.SHOW);
        });
    }

    static void stayOn(boolean on) {
        MainActivity a = now.get();
        if (a == null) return;
        a.runOnUiThread(() -> {
            if (on) a.getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
            else a.getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        });
    }

    /** What the page can ask for. */
    private final class Page {
        @JavascriptInterface
        public void ask(int n, String what, String arg) {
            switch (what) {
                case "state", "do" -> Wick.WORK.execute(() -> answer(n, new String(Wick.call(MainActivity.this, what, arg), StandardCharsets.UTF_8)));
                case "open" -> {
                    Uri u = Uri.parse(arg);
                    if ("https".equals(u.getScheme())) open(new Intent(Intent.ACTION_VIEW, u));
                    answer(n, "{}");
                }
                case "settings" -> {
                    open(new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:" + getPackageName())));
                    answer(n, "{}");
                }
                default -> answer(n, "{\"error\": \"Unknown request\"}");
            }
        }

        private void open(Intent i) {
            runOnUiThread(() -> {
                try {
                    startActivity(i);
                } catch (android.content.ActivityNotFoundException ignored) {
                    // a phone without a browser
                }
            });
        }

        private void answer(int n, String text) {
            runOnUiThread(() -> { if (!isDestroyed()) web.evaluateJavascript("wickAnswer(" + n + "," + JSONObject.quote(text) + ")", null); });
        }
    }
}
