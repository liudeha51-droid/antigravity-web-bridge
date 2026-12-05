package com.kingkiritozed.agybridge;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.ClipData;
import android.content.Intent;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.view.ViewGroup;
import android.webkit.CookieManager;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import android.widget.Toast;

import java.util.ArrayList;
import java.util.Locale;

@SuppressWarnings("deprecation")
public final class MainActivity extends Activity {
    // Don't reuse a code while a different result could still be in flight.
    private static final int PICKER_REQUEST = 41;
    private WebView webView;
    private ValueCallback<Uri[]> pendingChooser;
    private boolean pickerOpen;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        if (Build.VERSION.SDK_INT >= 30) getWindow().setDecorFitsSystemWindows(true);
        FrameLayout root = new FrameLayout(this);
        root.setFitsSystemWindows(true);
        webView = new WebView(this);
        root.addView(webView, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        setContentView(root);

        CookieManager cookies = CookieManager.getInstance();
        cookies.setAcceptCookie(true);
        cookies.setAcceptThirdPartyCookies(webView, true);

        WebSettings settings = webView.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setDatabaseEnabled(true);
        settings.setAllowContentAccess(true);
        settings.setAllowFileAccess(true);
        // Never grant file origins access to other file URLs or network origins.
        settings.setAllowFileAccessFromFileURLs(false);
        settings.setAllowUniversalAccessFromFileURLs(false);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        WebView.setWebContentsDebuggingEnabled(false);

        webView.setWebViewClient(new NavigationClient(this));
        webView.setWebChromeClient(new UploadClient(this));

        Bundle webState = state == null ? null : state.getBundle("web");
        if (webState == null || webView.restoreState(webState) == null) {
            webView.loadUrl(StartPage.URL);
        }
    }

    boolean showChooser(ValueCallback<Uri[]> callback, WebChromeClient.FileChooserParams params) {
        if (pickerOpen) {
            callback.onReceiveValue(null);
            return true;
        }
        pendingChooser = callback;
        pickerOpen = true;
        try {
            Intent pick = params.createIntent();
            pick.addCategory(Intent.CATEGORY_OPENABLE);
            pick.putExtra(Intent.EXTRA_ALLOW_MULTIPLE,
                    params.getMode() == WebChromeClient.FileChooserParams.MODE_OPEN_MULTIPLE);
            startActivityForResult(Intent.createChooser(pick, getText(R.string.select_files)),
                    PICKER_REQUEST);
        } catch (ActivityNotFoundException | SecurityException | IllegalArgumentException e) {
            completeChooser(null);
            Toast.makeText(this, R.string.no_picker, Toast.LENGTH_SHORT).show();
        }
        return true;
    }

    boolean handleNavigation(Uri uri, boolean userGesture) {
        String raw = uri.getScheme();
        if (raw == null) return true;
        String scheme = raw.toLowerCase(Locale.ROOT);
        if ("http".equals(scheme) || "https".equals(scheme)) return false;
        if (!userGesture) return true;
        // Don't pass arbitrary intent:, file:, content: or custom scheme links to Android.
        switch (scheme) {
            case "mailto": case "tel": case "sms": case "smsto": case "geo": case "market":
                try {
                    Intent open = new Intent(Intent.ACTION_VIEW, uri);
                    open.addCategory(Intent.CATEGORY_BROWSABLE);
                    startActivity(open);
                } catch (ActivityNotFoundException | SecurityException | IllegalArgumentException e) {
                    Toast.makeText(this, R.string.no_handler, Toast.LENGTH_SHORT).show();
                }
                break;
            default:
                break;
        }
        return true;
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode != PICKER_REQUEST || !pickerOpen) return;
        Uri[] result = null;
        if (resultCode == RESULT_OK && data != null) {
            // Accept only content URIs supplied by the system picker, never raw filesystem paths.
            try {
                ArrayList<Uri> safe = new ArrayList<>();
                ClipData clipData = data.getClipData();
                if (clipData != null) {
                    for (int i = 0; i < clipData.getItemCount(); i++) {
                        Uri uri = clipData.getItemAt(i).getUri();
                        if (uri != null && "content".equals(uri.getScheme())) safe.add(uri);
                    }
                }
                if (safe.isEmpty()) {
                    Uri[] selected = WebChromeClient.FileChooserParams.parseResult(resultCode, data);
                    if (selected != null) {
                        for (Uri uri : selected) {
                            if (uri != null && "content".equals(uri.getScheme())) safe.add(uri);
                        }
                    }
                }
                if (!safe.isEmpty()) result = safe.toArray(new Uri[0]);
            } catch (RuntimeException malformedResult) {
                // Treat a broken picker result the same as cancellation.
            }
        }
        completeChooser(result);
    }

    private void completeChooser(Uri[] result) {
        ValueCallback<Uri[]> callback = pendingChooser;
        pendingChooser = null;
        pickerOpen = false;
        if (callback != null) callback.onReceiveValue(result);
    }

    @Override
    protected void onSaveInstanceState(Bundle state) {
        super.onSaveInstanceState(state);
        Bundle webState = new Bundle();
        webView.saveState(webState);
        state.putBundle("web", webState);
    }

    @Override
    protected void onPause() {
        webView.onPause();
        CookieManager.getInstance().flush();
        super.onPause();
    }

    @Override
    protected void onResume() {
        super.onResume();
        webView.onResume();
    }

    @Override
    public void onBackPressed() {
        if (webView.canGoBack()) webView.goBack();
        else finish();
    }

    @Override
    protected void onDestroy() {
        completeChooser(null);
        webView.stopLoading();
        ViewGroup parent = (ViewGroup) webView.getParent();
        if (parent != null) parent.removeView(webView);
        webView.destroy();
        super.onDestroy();
    }
}

@SuppressWarnings("deprecation")
final class NavigationClient extends WebViewClient {
    private final MainActivity activity;

    NavigationClient(MainActivity activity) {
        this.activity = activity;
    }

    @Override
    public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
        return activity.handleNavigation(request.getUrl(), request.isForMainFrame() && request.hasGesture());
    }

    @Override
    public boolean shouldOverrideUrlLoading(WebView view, String url) {
        // The legacy overload has no frame or gesture metadata.
        return activity.handleNavigation(Uri.parse(url), false);
    }

    @Override
    public void onPageFinished(WebView view, String url) {
        CookieManager.getInstance().flush();
    }
}

final class UploadClient extends WebChromeClient {
    private final MainActivity activity;

    UploadClient(MainActivity activity) {
        this.activity = activity;
    }

    @Override
    public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback,
            FileChooserParams params) {
        return activity.showChooser(callback, params);
    }
}
