package com.zalize.kaogong;

import android.os.Bundle;
import android.webkit.WebView;
import android.widget.Toast;
import androidx.activity.OnBackPressedCallback;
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

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        getOnBackPressedDispatcher().addCallback(this, new OnBackPressedCallback(true) {
            @Override
            public void handleOnBackPressed() {
                WebView webView = getBridge() != null ? getBridge().getWebView() : null;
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
        });
    }
}
