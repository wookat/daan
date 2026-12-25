package com.zalize.kaogong;

import android.content.Intent;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.view.HapticFeedbackConstants;
import android.view.View;
import android.view.Window;
import android.webkit.JavascriptInterface;
import android.webkit.WebView;
import android.widget.Toast;
import androidx.activity.OnBackPressedCallback;
import androidx.core.view.WindowCompat;
import androidx.core.view.WindowInsetsControllerCompat;
import com.getcapacitor.BridgeActivity;

public class MainActivity extends BridgeActivity {
    private long lastBackPressMs = 0L;

    private static boolean isRootTabUrl(String url) {
        if (url == null || url.isEmpty()) return true;
        int hashIdx = url.indexOf('#');
        if (hashIdx < 0) return true;
        String hash = url.substring(hashIdx + 1);
        int qIdx = hash.indexOf('?');
        if (qIdx >= 0) hash = hash.substring(0, qIdx);
        return hash.isEmpty()
                || "/".equals(hash)
                || "/pages/home/home".equals(hash)
                || "/pages/book/book".equals(hash)
                || "/pages/stats/stats".equals(hash)
                || "/pages/ask/ask".equals(hash)
                || "/pages/profile/profile".equals(hash);
    }

    private void applySystemBars(boolean dark, String bgHex) {
        Window window = getWindow();
        if (window == null) return;
        int color;
        try {
            color = Color.parseColor(bgHex != null && bgHex.startsWith("#") ? bgHex : (dark ? "#15161c" : "#f6f7fb"));
        } catch (IllegalArgumentException e) {
            color = Color.parseColor(dark ? "#15161c" : "#f6f7fb");
        }
        window.setStatusBarColor(color);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            window.setNavigationBarColor(color);
        }
        View decor = window.getDecorView();
        WindowInsetsControllerCompat ctrl = WindowCompat.getInsetsController(window, decor);
        if (ctrl != null) {
            ctrl.setAppearanceLightStatusBars(!dark);
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                ctrl.setAppearanceLightNavigationBars(!dark);
            }
        }
    }

    private void handleSystemBackFallback(WebView webView) {
        if (webView != null && webView.canGoBack() && !isRootTabUrl(webView.getUrl())) {
            webView.goBack();
            return;
        }
        long now = System.currentTimeMillis();
        if (now - lastBackPressMs < 2000L) {
            finish();
        } else {
            lastBackPressMs = now;
            Toast.makeText(MainActivity.this, "再按一次退出答岸", Toast.LENGTH_SHORT).show();
        }
    }

    private final class DaanNativeBridge {
        @JavascriptInterface
        public void setSystemBars(final boolean dark, final String bgHex) {
            runOnUiThread(() -> applySystemBars(dark, bgHex));
        }

        @JavascriptInterface
        public void haptic(final String kind) {
            runOnUiThread(() -> {
                View decor = getWindow() != null ? getWindow().getDecorView() : null;
                if (decor == null) return;
                int code = HapticFeedbackConstants.KEYBOARD_TAP;
                if ("medium".equals(kind) || "heavy".equals(kind)) {
                    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                        code = HapticFeedbackConstants.REJECT;
                    } else {
                        code = HapticFeedbackConstants.LONG_PRESS;
                    }
                } else if ("success".equals(kind)) {
                    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                        code = HapticFeedbackConstants.CONFIRM;
                    }
                }
                decor.performHapticFeedback(code);
            });
        }

        @JavascriptInterface
        public boolean openExternalUrl(final String url) {
            if (url == null) return false;
            String trimmed = url.trim();
            if (!(trimmed.startsWith("https://") || trimmed.startsWith("http://") || trimmed.startsWith("mailto:"))) {
                return false;
            }
            runOnUiThread(() -> {
                try {
                    Intent intent = new Intent(Intent.ACTION_VIEW, Uri.parse(trimmed));
                    intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                    startActivity(intent);
                } catch (Exception ignored) {
                    Toast.makeText(MainActivity.this, "未找到可打开链接的应用", Toast.LENGTH_SHORT).show();
                }
            });
            return true;
        }
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        applySystemBars(false, "#f6f7fb");

        WebView webView = getBridge() != null ? getBridge().getWebView() : null;
        if (webView != null) {
            webView.addJavascriptInterface(new DaanNativeBridge(), "DaanNative");
        }

        getOnBackPressedDispatcher().addCallback(this, new OnBackPressedCallback(true) {
            @Override
            public void handleOnBackPressed() {
                WebView wv = getBridge() != null ? getBridge().getWebView() : null;
                if (wv == null) {
                    handleSystemBackFallback(null);
                    return;
                }
                wv.evaluateJavascript(
                        "(function(){try{return window.__daanConsumeBack&&window.__daanConsumeBack()?'1':'0';}catch(e){return '0';}})()",
                        value -> {
                            if ("\"1\"".equals(value) || "1".equals(value)) {
                                return;
                            }
                            handleSystemBackFallback(wv);
                        }
                );
            }
        });
    }
}
