package com.eonest.app;

import android.Manifest;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.annotation.SuppressLint;
import android.app.Activity;
import android.content.ContentResolver;
import android.content.ContentValues;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.database.Cursor;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.location.Location;
import android.location.LocationListener;
import android.location.LocationManager;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.provider.MediaStore;
import android.util.Base64;
import android.util.Size;
import android.view.KeyEvent;
import android.view.View;
import android.view.Window;
import android.webkit.GeolocationPermissions;
import android.webkit.JavascriptInterface;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import android.widget.Toast;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;

/**
 * 与安时册 · 外壳（1.2.0）
 * 只做三件事：把本地前端跑起来；提供应用内相册、相机、定位、外链的原生桥；状态栏跟着深浅色走。
 * 所有数据仍走后端接口，外壳不缓存任何业务数据。
 */
public class MainActivity extends Activity {

    private static final int REQ_FILE = 1001;        // WebView 文件选择（兜底）
    private static final int REQ_PERM_GEO = 1002;    // 定位权限
    private static final int REQ_PERM_MEDIA = 1003;  // 相册权限
    private static final int REQ_PERM_CAMERA = 1004; // 相机权限
    private static final int REQ_PERM_WRITE = 1006;  // 老系统写相册权限
    private static final int REQ_PERM_NOTIFY = 1007; // 通知权限（Android 13+）
    private static final String CH_ID = "eonest_msg";
    private static final int REQ_CAPTURE = 1005;     // 系统相机
    private static final int REQ_INAPP = 1007;       // 应用内相机

    private Uri captureUri;
    private File inAppFile;
    private boolean capturePending;

    private WebView web;
    private ValueCallback<Uri[]> fileCallback;
    private GeolocationPermissions.Callback geoCallback;
    private String geoOrigin;
    private long lastBackAt = 0L;
    private long lastBackDispatch = 0L;

    private boolean wantLocateAfterPerm = false;

    private LocationManager lm;
    private boolean locRunning = false;

    private final Handler ui = new Handler(Looper.getMainLooper());

    @SuppressLint("SetJavaScriptEnabled")
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        if (Build.VERSION.SDK_INT >= 21) {
            Window w = getWindow();
            w.setStatusBarColor(0xFFF8E7E1);
            w.setNavigationBarColor(0xFFFDF6F0);
            w.getDecorView().setSystemUiVisibility(
                    View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR | View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR);
        }

        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(0xFFFDF6F0);

        web = new WebView(this);
        web.setBackgroundColor(0xFFFDF6F0);

        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setDatabaseEnabled(true);
        s.setAllowFileAccess(true);
        s.setAllowContentAccess(true);
        s.setLoadWithOverviewMode(false);
        s.setUseWideViewPort(false);
        s.setBuiltInZoomControls(false);
        s.setDisplayZoomControls(false);
        s.setSupportZoom(false);
        s.setMediaPlaybackRequiresUserGesture(false);
        s.setMixedContentMode(WebSettings.MIXED_CONTENT_ALWAYS_ALLOW);
        s.setCacheMode(WebSettings.LOAD_DEFAULT);
        s.setGeolocationEnabled(true);
        if (Build.VERSION.SDK_INT >= 29) {
            s.setForceDark(WebSettings.FORCE_DARK_OFF);
        }

        ensureChannel();
        askNotifyQuietly();

        web.addJavascriptInterface(new Bridge(), "EonestNative");

        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, String url) {
                return openExternal(url);
            }

            @Override
            public boolean shouldOverrideUrlLoading(WebView view, android.webkit.WebResourceRequest req) {
                return openExternal(req.getUrl().toString());
            }
        });

        web.setWebChromeClient(new WebChromeClient() {
            @Override
            public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> cb,
                                             FileChooserParams params) {
                if (fileCallback != null) {
                    fileCallback.onReceiveValue(null);
                }
                fileCallback = cb;
                Intent pick = new Intent(Intent.ACTION_GET_CONTENT);
                pick.addCategory(Intent.CATEGORY_OPENABLE);
                pick.setType("image/*");
                pick.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);
                Intent capture = new Intent(MediaStore.ACTION_IMAGE_CAPTURE);
                Intent chooser = Intent.createChooser(pick, "选择照片");
                if (capture.resolveActivity(getPackageManager()) != null) {
                    chooser.putExtra(Intent.EXTRA_INITIAL_INTENTS, new Intent[]{capture});
                }
                try {
                    startActivityForResult(chooser, REQ_FILE);
                } catch (Exception e) {
                    fileCallback = null;
                    return false;
                }
                return true;
            }

            @Override
            public void onGeolocationPermissionsShowPrompt(String origin,
                                                           GeolocationPermissions.Callback callback) {
                if (hasGeoPerm()) {
                    callback.invoke(origin, true, false);
                    return;
                }
                geoCallback = callback;
                geoOrigin = origin;
                askGeo();
            }
        });

        root.addView(web, new FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT));
        setContentView(root);

        web.loadUrl("file:///android_asset/ui/index.html");
    }

    /* ================= 权限 ================= */

    private boolean hasGeoPerm() {
        return checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION)
                == PackageManager.PERMISSION_GRANTED;
    }

    private boolean hasMediaPerm() {
        if (Build.VERSION.SDK_INT >= 33) {
            if (checkSelfPermission("android.permission.READ_MEDIA_IMAGES")
                    == PackageManager.PERMISSION_GRANTED) return true;
            // Android 14+：只给了「选中的照片」也算能读（只是读不全）
            if (Build.VERSION.SDK_INT >= 34
                    && checkSelfPermission("android.permission.READ_MEDIA_VISUAL_USER_SELECTED")
                    == PackageManager.PERMISSION_GRANTED) return true;
            return false;
        }
        return checkSelfPermission(Manifest.permission.READ_EXTERNAL_STORAGE)
                == PackageManager.PERMISSION_GRANTED;
    }

    /** full=能看整个相册；partial=只选了部分照片（Android 14）；none=没权限 */
    private String mediaState() {
        if (Build.VERSION.SDK_INT >= 33) {
            if (checkSelfPermission("android.permission.READ_MEDIA_IMAGES")
                    == PackageManager.PERMISSION_GRANTED) return "full";
            if (Build.VERSION.SDK_INT >= 34
                    && checkSelfPermission("android.permission.READ_MEDIA_VISUAL_USER_SELECTED")
                    == PackageManager.PERMISSION_GRANTED) return "partial";
            return "none";
        }
        return checkSelfPermission(Manifest.permission.READ_EXTERNAL_STORAGE)
                == PackageManager.PERMISSION_GRANTED ? "full" : "none";
    }

    private void askFullMedia() {
        if (Build.VERSION.SDK_INT >= 34) {
            requestPermissions(new String[]{
                    "android.permission.READ_MEDIA_IMAGES",
                    "android.permission.READ_MEDIA_VISUAL_USER_SELECTED"}, REQ_PERM_MEDIA);
            return;
        }
        askMedia();
    }

    private boolean hasCameraPerm() {
        return checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED;
    }

    private void askGeo() {
        requestPermissions(new String[]{
                Manifest.permission.ACCESS_FINE_LOCATION,
                Manifest.permission.ACCESS_COARSE_LOCATION}, REQ_PERM_GEO);
    }

    private void askMedia() {
        String p = Build.VERSION.SDK_INT >= 33
                ? "android.permission.READ_MEDIA_IMAGES"
                : Manifest.permission.READ_EXTERNAL_STORAGE;
        requestPermissions(new String[]{p}, REQ_PERM_MEDIA);
    }

    private void askCamera() {
        requestPermissions(new String[]{Manifest.permission.CAMERA}, REQ_PERM_CAMERA);
    }

    /* ---------- 系统通知（1.3.16） ---------- */
    private void ensureChannel() {
        if (Build.VERSION.SDK_INT < 26) return;
        NotificationManager nm = (NotificationManager) getSystemService(NOTIFICATION_SERVICE);
        if (nm == null) return;
        NotificationChannel ch = new NotificationChannel(
                CH_ID, "与安时册消息", NotificationManager.IMPORTANCE_DEFAULT);
        ch.setDescription("TA 的留言、配对邀请和版本更新提醒");
        ch.enableVibration(true);
        nm.createNotificationChannel(ch);
    }

    private boolean hasNotifyPerm() {
        if (Build.VERSION.SDK_INT < 33) {
            NotificationManager nm = (NotificationManager) getSystemService(NOTIFICATION_SERVICE);
            return nm != null && nm.areNotificationsEnabled();
        }
        return checkSelfPermission("android.permission.POST_NOTIFICATIONS")
                == PackageManager.PERMISSION_GRANTED;
    }

    private void askNotify() {
        if (Build.VERSION.SDK_INT >= 33 && !hasNotifyPerm()) {
            requestPermissions(new String[]{"android.permission.POST_NOTIFICATIONS"}, REQ_PERM_NOTIFY);
        }
    }

    /** 启动时静默申请一次：Android 13+ 只会弹一次系统窗，之后走设置页 */
    private void askNotifyQuietly() {
        if (Build.VERSION.SDK_INT >= 33 && !hasNotifyPerm()) {
            try {
                requestPermissions(new String[]{"android.permission.POST_NOTIFICATIONS"}, REQ_PERM_NOTIFY);
            } catch (Exception ignored) {
            }
        }
    }

    /** 真发一条系统通知（App 在前台时也能在通知栏看到） */
    private void pushNotification(String title, String body) {
        try {
            ensureChannel();
            NotificationManager nm = (NotificationManager) getSystemService(NOTIFICATION_SERVICE);
            if (nm == null) return;
            Intent it = new Intent(this, MainActivity.class);
            it.setFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP);
            PendingIntent pi = PendingIntent.getActivity(this,
                    (int) (System.currentTimeMillis() % 1000), it,
                    PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
            Notification.Builder b = Build.VERSION.SDK_INT >= 26
                    ? new Notification.Builder(this, CH_ID)
                    : new Notification.Builder(this);
            b.setSmallIcon(android.R.drawable.ic_dialog_info)
                    .setContentTitle(title == null || title.isEmpty() ? "与安时册" : title)
                    .setContentText(body == null ? "" : body)
                    .setStyle(new Notification.BigTextStyle().bigText(body == null ? "" : body))
                    .setAutoCancel(true)
                    .setContentIntent(pi);
            nm.notify((int) (System.currentTimeMillis() % 100000), b.build());
        } catch (Exception ignored) {
        }
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] results) {
        boolean ok = results.length > 0 && results[0] == PackageManager.PERMISSION_GRANTED;
        if (requestCode == REQ_PERM_GEO) {
            if (geoCallback != null) {
                geoCallback.invoke(geoOrigin, ok, false);
                geoCallback = null;
            }
            if (ok && wantLocateAfterPerm) {
                wantLocateAfterPerm = false;
                startLocation();
            } else if (!ok) {
                callJs("window.EonestPermission&&window.EonestPermission('location')");
            }
            return;
        }
        if (requestCode == REQ_PERM_MEDIA) {
            String st = mediaState();
            if ("none".equals(st)) {
                callJs("window.EonestPermission&&window.EonestPermission('storage')");
            } else {
                // 告诉前端现在的权限级别：full=整个相册，partial=只选了部分（Android 14）
                callJs("window.EonestStorage&&window.EonestStorage('" + st + "')");
            }
            return;
        }
        if (requestCode == REQ_PERM_CAMERA) {
            if (ok) {
                startCapture();
            } else {
                callJs("window.EonestPermission&&window.EonestPermission('camera')");
            }
            return;
        }
        if (requestCode == REQ_PERM_NOTIFY) {
            callJs("window.EonestNotifyPerm&&window.EonestNotifyPerm(" + ok + ")");
            return;
        }
        if (requestCode == REQ_PERM_WRITE) {
            if (ok) startCapture();
            else callJs("window.EonestPermission&&window.EonestPermission('storage')");
            return;
        }
        super.onRequestPermissionsResult(requestCode, permissions, results);
    }

    /* ================= JS 回调 ================= */

    private void callJs(final String js) {
        ui.post(new Runnable() {
            @Override
            public void run() {
                if (web != null) {
                    try {
                        web.evaluateJavascript(js, null);
                    } catch (Exception ignored) {
                    }
                }
            }
        });
    }

    private void toast(final String msg) {
        ui.post(new Runnable() {
            @Override
            public void run() {
                Toast.makeText(MainActivity.this, msg, Toast.LENGTH_SHORT).show();
            }
        });
    }

    /* ================= 相册 ================= */

    /** 读相册索引，返回 [{id,name,date,w,h,bucket,thumb}]，thumb 是小图 dataURL */
    private String listPhotos(int limit) {
        if (!hasMediaPerm()) {
            askMedia();
            return "[]";
        }
        if (limit <= 0 || limit > 500) limit = 200;
        JSONArray arr = new JSONArray();
        boolean withBucket = Build.VERSION.SDK_INT >= 29;
        String[] proj = withBucket ? new String[]{
                MediaStore.Images.Media._ID,
                MediaStore.Images.Media.DISPLAY_NAME,
                MediaStore.Images.Media.DATE_ADDED,
                MediaStore.Images.Media.WIDTH,
                MediaStore.Images.Media.HEIGHT,
                "bucket_id",
                "bucket_display_name"
        } : new String[]{
                MediaStore.Images.Media._ID,
                MediaStore.Images.Media.DISPLAY_NAME,
                MediaStore.Images.Media.DATE_ADDED,
                MediaStore.Images.Media.WIDTH,
                MediaStore.Images.Media.HEIGHT
        };
        Cursor c = null;
        try {
            c = getContentResolver().query(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, proj,
                    null, null, MediaStore.Images.Media.DATE_ADDED + " DESC");
            if (c == null) return "[]";
            int n = 0;
            while (c.moveToNext() && n < limit) {
                long id = c.getLong(0);
                String name = c.getString(1);
                long added = c.getLong(2) * 1000L;
                int w = c.getInt(3);
                int h = c.getInt(4);
                String bucket = "其他";
                if (withBucket) {
                    String bn = c.getString(6);
                    if (bn != null && bn.trim().length() > 0) bucket = bn.trim();
                }
                String thumb = thumbOf(id, 200);
                if (thumb == null) continue;
                JSONObject o = new JSONObject();
                o.put("id", String.valueOf(id));
                o.put("name", name == null ? "" : name);
                o.put("date", added);
                o.put("w", w);
                o.put("h", h);
                o.put("bucket", bucket);
                o.put("thumb", thumb);
                arr.put(o);
                n++;
            }
        } catch (Exception e) {
            return "[]";
        } finally {
            if (c != null) c.close();
        }
        return arr.toString();
    }

    private String thumbOf(long id, int size) {
        Bitmap bmp = null;
        try {
            Uri uri = Uri.withAppendedPath(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, String.valueOf(id));
            if (Build.VERSION.SDK_INT >= 29) {
                bmp = getContentResolver().loadThumbnail(uri, new Size(size, size), null);
            } else {
                bmp = MediaStore.Images.Thumbnails.getThumbnail(getContentResolver(), id,
                        MediaStore.Images.Thumbnails.MINI_KIND, null);
            }
        } catch (Exception ignored) {
        }
        if (bmp == null) {
            try {
                bmp = decodeSampled(id, size);
            } catch (Exception ignored) {
            }
        }
        if (bmp == null) return null;
        return "data:image/jpeg;base64," + Base64.encodeToString(jpeg(bmp, 62), Base64.NO_WRAP);
    }

    /** 取原图并压到 maxSize 以内，返回 dataURL */
    private String readPhoto(String idStr, int maxSize) {
        long id;
        try {
            id = Long.parseLong(idStr);
        } catch (Exception e) {
            return "";
        }
        if (maxSize <= 0 || maxSize > 2000) maxSize = 1400;
        Bitmap bmp = null;
        try {
            bmp = decodeSampled(id, maxSize);
        } catch (Exception ignored) {
        }
        if (bmp == null) return "";
        return "data:image/jpeg;base64," + Base64.encodeToString(jpeg(bmp, 84), Base64.NO_WRAP);
    }

    private Bitmap decodeSampled(long id, int maxSide) throws Exception {
        Uri uri = Uri.withAppendedPath(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, String.valueOf(id));
        ContentResolver cr = getContentResolver();
        BitmapFactory.Options bounds = new BitmapFactory.Options();
        bounds.inJustDecodeBounds = true;
        InputStream in = cr.openInputStream(uri);
        BitmapFactory.decodeStream(in, null, bounds);
        if (in != null) in.close();
        int sample = 1;
        int longest = Math.max(bounds.outWidth, bounds.outHeight);
        while (longest / sample > maxSide * 2) sample *= 2;

        BitmapFactory.Options opts = new BitmapFactory.Options();
        opts.inSampleSize = sample;
        in = cr.openInputStream(uri);
        Bitmap bmp = BitmapFactory.decodeStream(in, null, opts);
        if (in != null) in.close();
        if (bmp == null) return null;
        return scaleTo(bmp, maxSide);
    }

    private Bitmap scaleTo(Bitmap src, int maxSide) {
        int w = src.getWidth(), h = src.getHeight();
        int longest = Math.max(w, h);
        if (longest <= maxSide) return src;
        float k = (float) maxSide / longest;
        Bitmap out = Bitmap.createScaledBitmap(src, Math.round(w * k), Math.round(h * k), true);
        if (out != src) src.recycle();
        return out;
    }

    private byte[] jpeg(Bitmap bmp, int quality) {
        ByteArrayOutputStream bos = new ByteArrayOutputStream();
        bmp.compress(Bitmap.CompressFormat.JPEG, quality, bos);
        bmp.recycle();
        return bos.toByteArray();
    }

    /* ================= 相机 ================= */

    private void startCapture() {
        if (!hasCameraPerm()) {
            askCamera();
            return;
        }
        if (Build.VERSION.SDK_INT <= 28
                && checkSelfPermission(Manifest.permission.WRITE_EXTERNAL_STORAGE)
                != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[]{Manifest.permission.WRITE_EXTERNAL_STORAGE},
                    REQ_PERM_WRITE);
            return;
        }
        ContentValues cv = new ContentValues();
        cv.put(MediaStore.Images.Media.DISPLAY_NAME, "eonest_" + System.currentTimeMillis() + ".jpg");
        cv.put(MediaStore.Images.Media.MIME_TYPE, "image/jpeg");
        if (Build.VERSION.SDK_INT >= 29) {
            cv.put(MediaStore.Images.Media.RELATIVE_PATH, "Pictures/Eonest");
            cv.put(MediaStore.Images.Media.IS_PENDING, 1);
        }
        Uri target = null;
        try {
            target = getContentResolver().insert(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, cv);
        } catch (Exception ignored) {
        }

        Intent i = new Intent(MediaStore.ACTION_IMAGE_CAPTURE);
        if (target != null) {
            i.putExtra(MediaStore.EXTRA_OUTPUT, target);
            i.addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION | Intent.FLAG_GRANT_READ_URI_PERMISSION);
        }
        boolean systemCam = i.resolveActivity(getPackageManager()) != null;
        if (!systemCam || target == null) {
            /* 没有系统相机（或系统相机起不来）→ 用应用内相机，照片同样写进相册 */
            startInAppCamera(target);
            return;
        }
        try {
            captureUri = target;
            capturePending = true;
            startActivityForResult(i, REQ_CAPTURE);
        } catch (Exception e) {
            startInAppCamera(target);
        }
    }

    /** 应用内相机：写进同一个 MediaStore 条目，回来照常收尾 */
    private void startInAppCamera(Uri target) {
        if (target == null) {
            /* MediaStore 也写不进去时，退到应用私有目录，只把图回传给前端 */
            try {
                File dir = new File(getCacheDir(), "shots");
                if (!dir.exists()) dir.mkdirs();
                File f = new File(dir, "shot_" + System.currentTimeMillis() + ".jpg");
                InAppCameraActivity.start(this, Uri.fromFile(f), REQ_INAPP);
                inAppFile = f;
                return;
            } catch (Exception ignored) {
            }
            toast("相机不可用");
            callJs("window.EonestPhoto&&window.EonestPhoto('')");
            return;
        }
        captureUri = target;
        InAppCameraActivity.start(this, target, REQ_INAPP);
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        if (requestCode == REQ_INAPP) {
            Uri uri = captureUri;
            captureUri = null;
            if (resultCode != RESULT_OK) {
                if (uri != null) {
                    try {
                        getContentResolver().delete(uri, null, null);
                    } catch (Exception ignored) {
                    }
                }
                if (inAppFile != null) {
                    try {
                        inAppFile.delete();
                    } catch (Exception ignored) {
                    }
                    inAppFile = null;
                }
                callJs("window.EonestPhoto&&window.EonestPhoto('')");
                return;
            }
            Uri readUri = uri;
            if (readUri == null && inAppFile != null) readUri = Uri.fromFile(inAppFile);
            inAppFile = null;
            finalizeShot(readUri);
            return;
        }
        if (requestCode == REQ_CAPTURE) {
            Uri uri = captureUri;
            captureUri = null;
            capturePending = false;
            if (uri == null) return;
            if (resultCode == RESULT_OK) {
                finalizeShot(uri);
            } else {
                try {
                    getContentResolver().delete(uri, null, null);
                } catch (Exception ignored) {
                }
                callJs("window.EonestPhoto&&window.EonestPhoto('')");
            }
            return;
        }

        if (requestCode == REQ_FILE) {
            Uri[] out = null;
            if (resultCode == RESULT_OK && data != null) {
                if (data.getData() != null) {
                    out = new Uri[]{data.getData()};
                } else if (data.getClipData() != null) {
                    int n = data.getClipData().getItemCount();
                    out = new Uri[n];
                    for (int i = 0; i < n; i++) {
                        out[i] = data.getClipData().getItemAt(i).getUri();
                    }
                } else if (data.getExtras() != null
                        && data.getExtras().get("data") instanceof Bitmap) {
                    Bitmap bmp = (Bitmap) data.getExtras().get("data");
                    try {
                        File f = new File(getCacheDir(), "shot_" + System.currentTimeMillis() + ".jpg");
                        FileOutputStream fos = new FileOutputStream(f);
                        bmp.compress(Bitmap.CompressFormat.JPEG, 90, fos);
                        fos.close();
                        out = new Uri[]{Uri.fromFile(f)};
                    } catch (Exception ignored) {
                    }
                }
            }
            if (fileCallback != null) {
                fileCallback.onReceiveValue(out);
                fileCallback = null;
            }
            return;
        }
        super.onActivityResult(requestCode, resultCode, data);
    }

    /** 拍完收尾：结束 pending、等文件真正落盘后再读一次给前端 */
    private void finalizeShot(final Uri uri) {
        if (uri == null) {
            toast("读取照片失败");
            callJs("window.EonestPhoto&&window.EonestPhoto('')");
            return;
        }
        if (Build.VERSION.SDK_INT >= 29 && "content".equals(uri.getScheme())) {
            ContentValues cv = new ContentValues();
            cv.put(MediaStore.Images.Media.IS_PENDING, 0);
            try {
                getContentResolver().update(uri, cv, null, null);
            } catch (Exception ignored) {
            }
        }
        new Handler(Looper.getMainLooper()).postDelayed(new Runnable() {
            int tries = 0;

            @Override
            public void run() {
                String dataUrl = dataUrlOf(uri, 1400);
                if (dataUrl != null) {
                    callJs("window.EonestPhoto&&window.EonestPhoto('" + dataUrl + "')");
                    return;
                }
                if (++tries < 5) {
                    new Handler(Looper.getMainLooper()).postDelayed(this, 220);
                } else {
                    toast("读取照片失败");
                    callJs("window.EonestPhoto&&window.EonestPhoto('')");
                }
            }
        }, 120);
    }

    private String dataUrlOf(Uri uri, int maxSide) {
        try {
            ContentResolver cr = getContentResolver();
            BitmapFactory.Options bounds = new BitmapFactory.Options();
            bounds.inJustDecodeBounds = true;
            InputStream in = cr.openInputStream(uri);
            BitmapFactory.decodeStream(in, null, bounds);
            if (in != null) in.close();
            int sample = 1;
            int longest = Math.max(bounds.outWidth, bounds.outHeight);
            while (longest / sample > maxSide * 2) sample *= 2;

            BitmapFactory.Options opts = new BitmapFactory.Options();
            opts.inSampleSize = sample;
            in = cr.openInputStream(uri);
            Bitmap bmp = BitmapFactory.decodeStream(in, null, opts);
            if (in != null) in.close();
            if (bmp == null) return null;
            bmp = scaleTo(bmp, maxSide);
            return "data:image/jpeg;base64,"
                    + Base64.encodeToString(jpeg(bmp, 84), Base64.NO_WRAP);
        } catch (Exception e) {
            return null;
        }
    }

    /* ================= 定位 ================= */

    private final LocationListener locListener = new LocationListener() {
        @Override
        public void onLocationChanged(Location loc) {
            if (loc == null) return;
            callJs("window.EonestLocation&&window.EonestLocation("
                    + loc.getLatitude() + "," + loc.getLongitude() + ","
                    + (loc.hasAccuracy() ? loc.getAccuracy() : 0f) + ")");
        }

        @Override
        public void onStatusChanged(String provider, int status, Bundle extras) {
        }

        @Override
        public void onProviderEnabled(String provider) {
        }

        @Override
        public void onProviderDisabled(String provider) {
        }
    };

    private void startLocation() {
        if (!hasGeoPerm()) {
            wantLocateAfterPerm = true;
            askGeo();
            return;
        }
        if (locRunning) return;
        try {
            lm = (LocationManager) getSystemService(LOCATION_SERVICE);
            if (lm == null) return;
            if (lm.isProviderEnabled(LocationManager.GPS_PROVIDER)) {
                lm.requestLocationUpdates(LocationManager.GPS_PROVIDER, 8000, 0f, locListener);
            }
            if (lm.isProviderEnabled(LocationManager.NETWORK_PROVIDER)) {
                lm.requestLocationUpdates(LocationManager.NETWORK_PROVIDER, 8000, 0f, locListener);
            }
            locRunning = true;
            Location last = lastKnown();
            if (last != null) {
                callJs("window.EonestLocation&&window.EonestLocation("
                        + last.getLatitude() + "," + last.getLongitude() + ","
                        + (last.hasAccuracy() ? last.getAccuracy() : 0f) + ")");
            }
        } catch (Exception ignored) {
        }
    }

    private void stopLocation() {
        try {
            if (lm != null && locRunning) lm.removeUpdates(locListener);
        } catch (Exception ignored) {
        }
        locRunning = false;
    }

    private Location lastKnown() {
        try {
            Location a = lm.getLastKnownLocation(LocationManager.GPS_PROVIDER);
            Location b = lm.getLastKnownLocation(LocationManager.NETWORK_PROVIDER);
            if (a == null) return b;
            if (b == null) return a;
            return a.getTime() > b.getTime() ? a : b;
        } catch (Exception e) {
            return null;
        }
    }

    private void locateOnce() {
        if (!hasGeoPerm()) {
            wantLocateAfterPerm = true;
            askGeo();
            return;
        }
        try {
            if (lm == null) lm = (LocationManager) getSystemService(LOCATION_SERVICE);
            Location last = lastKnown();
            if (last != null) {
                callJs("window.EonestLocation&&window.EonestLocation("
                        + last.getLatitude() + "," + last.getLongitude() + ","
                        + (last.hasAccuracy() ? last.getAccuracy() : 0f) + ")");
            }
            startLocation();
        } catch (Exception ignored) {
        }
    }

    /* ================= 应用内下载安装 ================= */

    private void js(final String code) {
        if (web == null) return;
        post(new Runnable() {
            @Override
            public void run() {
                try { web.evaluateJavascript(code, null); } catch (Exception ignored) {}
            }
        });
    }

    private void post(Runnable r) {
        if (ui != null) ui.post(r);
    }

    void downloadAndInstall(final String url) {
        downloadAndInstall(url, false);
    }

    private void downloadAndInstall(final String url, final boolean retried) {
        if (url == null || url.isEmpty()) return;
        if (Build.VERSION.SDK_INT >= 26 && !getPackageManager().canRequestPackageInstalls()) {
            toast("请先允许「安装未知应用」，再点一次更新");
            try {
                startActivity(new Intent(
                        android.provider.Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                        Uri.parse("package:" + getPackageName())));
            } catch (Exception ignored) {}
            return;
        }
        js("EonestInstall('start')");
        new Thread(new Runnable() {
            @Override
            public void run() {
                java.io.File dir = new java.io.File(getFilesDir(), "apk");
                if (!dir.exists()) dir.mkdirs();
                java.io.File out = new java.io.File(dir, "eonest-update.apk");
                if (out.exists()) out.delete();
                java.net.HttpURLConnection conn = null;
                java.io.InputStream in = null;
                java.io.FileOutputStream fo = null;
                try {
                    String bust = url + (url.indexOf('?') >= 0 ? "&" : "?") + "t=" + System.currentTimeMillis();
                    java.net.URL u = new java.net.URL(bust);
                    conn = (java.net.HttpURLConnection) u.openConnection();
                    conn.setInstanceFollowRedirects(true);
                    conn.setConnectTimeout(20000);
                    conn.setReadTimeout(30000);
                    conn.setRequestProperty("User-Agent", "EonestApp");
                    conn.connect();
                    int code = conn.getResponseCode();
                    if (code != 200) throw new java.io.IOException("HTTP " + code);
                    int total = conn.getContentLength();
                    in = conn.getInputStream();
                    fo = new java.io.FileOutputStream(out);
                    byte[] buf = new byte[8192];
                    long got = 0;
                    int n;
                    int lastPct = -10;
                    while ((n = in.read(buf)) > 0) {
                        fo.write(buf, 0, n);
                        got += n;
                        if (total > 0) {
                            int pct = (int) (got * 100 / total);
                            if (pct >= lastPct + 10) {
                                lastPct = pct;
                                js("EonestInstall('progress','" + pct + "')");
                            }
                        }
                    }
                    fo.flush();
                    fo.close();
                    fo = null;
                    in.close();
                    in = null;
                    final java.io.File apk = out;
                    // 校验下载到的包确实比当前版本新，避免边缘缓存把旧包塞回来白装一遍
                    long curCode = 0, newCode = 0;
                    String newName = "";
                    try {
                        curCode = verCode(getPackageManager().getPackageInfo(getPackageName(), 0));
                    } catch (Exception ignored) {}
                    android.content.pm.PackageInfo pi =
                            getPackageManager().getPackageArchiveInfo(apk.getAbsolutePath(), 0);
                    if (pi == null) {
                        apk.delete();
                        js("EonestInstall('error','下载到的安装包损坏，请重试')");
                        return;
                    }
                    newCode = verCode(pi);
                    newName = pi.versionName == null ? ("build " + newCode) : pi.versionName;
                    if (newCode <= curCode) {
                        apk.delete();
                        if (!retried) {
                            js("EonestInstall('retry','拿到的还是旧包 ' + newName + '，正在换地址重下')");
                            downloadAndInstall(url, true);
                            return;
                        }
                        js("EonestInstall('stale','服务器上还是旧包 ' + newName)");
                        return;
                    }
                    js("EonestInstall('done')");
                    post(new Runnable() {
                        @Override
                        public void run() {
                            installApk(apk);
                        }
                    });
                } catch (Exception e) {
                    String m = e.getMessage();
                    if (m == null) m = e.getClass().getSimpleName();
                    m = m.replace("'", "").replace("\n", " ");
                    js("EonestInstall('error','" + m + "')");
                } finally {
                    try { if (fo != null) fo.close(); } catch (Exception ignored) {}
                    try { if (in != null) in.close(); } catch (Exception ignored) {}
                    try { if (conn != null) conn.disconnect(); } catch (Exception ignored) {}
                }
            }
        }).start();
    }

    private static long verCode(android.content.pm.PackageInfo pi) {
        if (pi == null) return 0L;
        if (Build.VERSION.SDK_INT >= 28) return pi.getLongVersionCode();
        try {
            java.lang.reflect.Field f = pi.getClass().getField("versionCode");
            return ((Number) f.get(pi)).longValue();
        } catch (Exception e) { return 0L; }
    }

    private void installApk(java.io.File f) {
        try {
            Uri uri = com.eonest.app.ApkProvider.uriFor(f);
            Intent i = new Intent(Intent.ACTION_VIEW);
            i.setDataAndType(uri, "application/vnd.android.package-archive");
            i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_ACTIVITY_NEW_TASK);
            startActivity(i);
        } catch (Exception e) {
            toast("打开安装界面失败：" + e.getMessage());
        }
    }

    /* ================= 外链 ================= */

    private boolean openExternal(String url) {
        if (url == null) return false;
        if (url.startsWith("file://") || url.startsWith("about:") || url.startsWith("blob:")) return false;
        try {
            startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url)));
        } catch (Exception ignored) {
        }
        return true;
    }

    /* ================= 返回键 ================= */

    /** 兜底：无论焦点在 WebView、输入框还是别处，返回键都在这里被截住 */
    @Override
    public boolean dispatchKeyEvent(KeyEvent event) {
        if (event.getKeyCode() == KeyEvent.KEYCODE_BACK) {
            if (event.getAction() == KeyEvent.ACTION_UP) handleBack();
            return true;
        }
        return super.dispatchKeyEvent(event);
    }

    @Override
    public boolean onKeyDown(int keyCode, KeyEvent event) {
        if (keyCode == KeyEvent.KEYCODE_BACK) {
            handleBack();
            return true;
        }
        return super.onKeyDown(keyCode, event);
    }

    /** 系统返回键 / 手势返回都走这里（targetSdk 34 上两者可能各来一次，做去抖） */
    @Override
    public void onBackPressed() {
        handleBack();
    }

    private void handleBack() {
        long t = System.currentTimeMillis();
        if (t - lastBackDispatch < 120) return;
        lastBackDispatch = t;
        if (capturePending) return;
        if (web == null) { quitTwice(); return; }
        final WebView w = web;
        try {
            w.evaluateJavascript("(window.EonestBack ? window.EonestBack() : 'exit')",
                new android.webkit.ValueCallback<String>() {
                    @Override
                    public void onReceiveValue(String value) {
                        String v = value == null ? "" : value.trim().replace("\"", "");
                        if ("handled".equals(v)) return;   // 前端已经退了一层
                        quitTwice();                       // 回到桌面 / 再按一次退出
                    }
                });
        } catch (Exception e) {
            quitTwice();
        }
    }

    private void quitTwice() {
        long now = System.currentTimeMillis();
        if (now - lastBackAt > 1800) {
            lastBackAt = now;
            Toast.makeText(MainActivity.this, "再按一次退出", Toast.LENGTH_SHORT).show();
            return;
        }
        finish();
    }

    @Override
    protected void onPause() {
        super.onPause();
        stopLocation();
    }

    @Override
    protected void onResume() {
        super.onResume();
        // 前端会自己判断是否要开定位，这里不主动开
    }

    @Override
    protected void onDestroy() {
        stopLocation();
        if (web != null) {
            web.destroy();
        }
        super.onDestroy();
    }

    /* ================= 原生桥 ================= */

    private class Bridge {

        @JavascriptInterface
        public void notify(final String title, final String body) {
            ui.post(new Runnable() {
                @Override
                public void run() {
                    pushNotification(title, body);
                }
            });
        }

        @JavascriptInterface
        public boolean hasNotify() {
            return hasNotifyPerm();
        }

        @JavascriptInterface
        public void askNotifyPerm() {
            ui.post(new Runnable() {
                @Override
                public void run() {
                    askNotify();
                }
            });
        }

        /** 前端写小组件内容：days 显示大字，sub 是小字，title 是顶部 */
        @JavascriptInterface
        public void setWidget(final String days, final String sub) {
            try {
                SharedPreferences sp = getSharedPreferences(EonestWidgetBase.PREFS, MODE_PRIVATE);
                sp.edit().putString("days", days == null ? "" : days)
                        .putString("sub", sub == null ? "" : sub)
                        .putString("title", "与安时册")
                        .apply();
                ui.post(new Runnable() {
                    @Override
                    public void run() {
                        EonestWidgetBase.refreshAll(MainActivity.this);
                    }
                });
            } catch (Exception ignored) {
            }
        }

        /** 1.3.17 小组件配色：bg 底色 / text 文字色 / accent 小标题色 */
        @JavascriptInterface
        public void applyWidgetStyle(final String bg, final String text, final String accent) {
            try {
                SharedPreferences sp = getSharedPreferences(EonestWidgetBase.PREFS, MODE_PRIVATE);
                sp.edit().putString("bg", bg == null ? "" : bg)
                        .putString("text", text == null ? "" : text)
                        .putString("accent", accent == null ? "" : accent)
                        .apply();
                ui.post(new Runnable() {
                    @Override
                    public void run() {
                        EonestWidgetBase.refreshAll(MainActivity.this);
                    }
                });
            } catch (Exception ignored) {
            }
        }

        /** 1.3.17 把指定尺寸的小组件加到桌面：1=1x2 2=2x2 3=2x3 */
        @JavascriptInterface
        public void pinWidget(final int variant) {
            ui.post(new Runnable() {
                @Override
                public void run() {
                    try {
                        android.content.ComponentName cn = new android.content.ComponentName(
                                MainActivity.this,
                                variant == 2 ? EonestWidget2.class
                                        : (variant == 3 ? EonestWidget3.class : EonestWidget1.class));
                        EonestWidgetBase.refreshAll(MainActivity.this);
                        if (Build.VERSION.SDK_INT >= 26) {
                            android.appwidget.AppWidgetManager.getInstance(MainActivity.this)
                                    .requestPinAppWidget(cn, null, null);
                            Toast.makeText(MainActivity.this, "在弹窗里点「添加」即可", Toast.LENGTH_SHORT).show();
                        } else {
                            Toast.makeText(MainActivity.this, "长按桌面空白处添加小组件", Toast.LENGTH_LONG).show();
                        }
                    } catch (Exception e) {
                        Toast.makeText(MainActivity.this, "请在桌面长按空白处手动添加", Toast.LENGTH_LONG).show();
                    }
                }
            });
        }

        /** 1.3.17 保存共享相册里的照片到系统相册 */
        @JavascriptInterface
        public void saveImage(final String url, final String token) {
            if (url == null || url.isEmpty()) return;
            PhotoSaver.save(MainActivity.this, url, token, ui);
        }

        /** 1.3.18 小组件内容形态：text=文字（天数/清单） photo=一张照片 */
        @JavascriptInterface
        public void setWidgetMode(final String mode) {
            try {
                getSharedPreferences(EonestWidgetBase.PREFS, MODE_PRIVATE).edit()
                        .putString("mode", mode == null ? "text" : mode).apply();
                ui.post(new Runnable() {
                    @Override public void run() { EonestWidgetBase.refreshAll(MainActivity.this); }
                });
            } catch (Exception ignored) {}
        }

        /** 1.3.18 小组件圆角（dp） */
        @JavascriptInterface
        public void setWidgetRadius(final int dp) {
            try {
                getSharedPreferences(EonestWidgetBase.PREFS, MODE_PRIVATE).edit()
                        .putInt("radius", dp).apply();
                ui.post(new Runnable() {
                    @Override public void run() { EonestWidgetBase.refreshAll(MainActivity.this); }
                });
            } catch (Exception ignored) {}
        }

        /** 1.3.18 小组件放一张照片（先下到本地，再裁圆角） */
        @JavascriptInterface
        public void setWidgetPhoto(final String url, final String token) {
            if (url == null || url.isEmpty()) return;
            new Thread(new Runnable() {
                @Override public void run() {
                    String msg = "照片已放到小卡上";
                    try {
                        byte[] data = PhotoSaver.fetch(url, token, 0);
                        if (data == null || data.length < 32) {
                            msg = "这张照片没取到";
                            final String m = msg;
                            ui.post(new Runnable() { @Override public void run() {
                                Toast.makeText(MainActivity.this, m, Toast.LENGTH_SHORT).show(); } });
                            return;
                        }
                        java.io.File f = new java.io.File(getFilesDir(), EonestWidgetBase.PHOTO_FILE);
                        java.io.FileOutputStream fo = new java.io.FileOutputStream(f);
                        fo.write(data); fo.flush(); fo.close();
                    } catch (Exception e) {
                        msg = "存照片失败，换一张试试";
                    }
                    final String m = msg;
                    ui.post(new Runnable() {
                        @Override public void run() {
                            EonestWidgetBase.refreshAll(MainActivity.this);
                            Toast.makeText(MainActivity.this, m, Toast.LENGTH_SHORT).show();
                        }
                    });
                }
            }).start();
        }

        /** 1.3.18 打开本应用的系统设置页（权限被拒后只能从设置里开） */
        @JavascriptInterface
        public boolean openSettings() {
            try {
                Intent it = new Intent(android.provider.Settings.ACTION_APPLICATION_DETAILS_SETTINGS);
                it.setData(android.net.Uri.parse("package:" + getPackageName()));
                it.setFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                startActivity(it);
                return true;
            } catch (Exception e) {
                try {
                    Intent it = new Intent(android.provider.Settings.ACTION_SETTINGS);
                    it.setFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                    startActivity(it);
                    return true;
                } catch (Exception e2) {
                    return false;
                }
            }
        }

        /** 1.3.18 一次把通知、相册、相机、定位都申请一遍 */
        @JavascriptInterface
        public void requestAllPerms() {
            ui.post(new Runnable() {
                @Override public void run() {
                    try { askNotify(); } catch (Exception ignored) {}
                    try { if (!hasCameraPerm()) askCamera(); } catch (Exception ignored) {}
                    try { if (!hasGeoPerm()) askGeo(); } catch (Exception ignored) {}
                    try { if (!hasMediaPerm()) askFullMedia(); } catch (Exception ignored) {}
                }
            });
        }

        /** 1.3.18 当前权限总览：notify / media(full|partial|none) / camera / geo */
        @JavascriptInterface
        public String permState() {
            return "{\"notify\":" + hasNotifyPerm()
                    + ",\"media\":\"" + mediaState() + "\""
                    + ",\"camera\":" + hasCameraPerm()
                    + ",\"geo\":" + hasGeoPerm() + "}";
        }

        /** 1.3.22 「使用情况访问」是否已授权（Android 10+ 走 unsafeCheckOp） */
        @JavascriptInterface
        public boolean hasUsageAccess() {
            try {
                android.app.AppOpsManager am =
                        (android.app.AppOpsManager) getSystemService("appops");
                int mode;
                if (Build.VERSION.SDK_INT >= 29) {
                    mode = am.unsafeCheckOpNoThrow(android.app.AppOpsManager.OPSTR_GET_USAGE_STATS,
                            android.os.Process.myUid(), getPackageName());
                } else {
                    mode = am.checkOpNoThrow(android.app.AppOpsManager.OPSTR_GET_USAGE_STATS,
                            android.os.Process.myUid(), getPackageName());
                }
                return mode == android.app.AppOpsManager.MODE_ALLOWED;
            } catch (Exception e) {
                return false;
            }
        }

        /** 1.3.22 跳到系统的「使用情况访问」设置页 */
        @JavascriptInterface
        public boolean openUsageAccess() {
            try {
                Intent it = new Intent(android.provider.Settings.ACTION_USAGE_ACCESS_SETTINGS);
                it.setFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                startActivity(it);
                return true;
            } catch (Exception e) {
                return openSettings();
            }
        }

        /** 1.3.22 今天各应用的前台时长（凌晨到现在），按从大到小返回 */
        @JavascriptInterface
        public String usageStats(int days) {
            org.json.JSONObject root = new org.json.JSONObject();
            try {
                if (!hasUsageAccess()) {
                    root.put("ok", false);
                    root.put("need", true);
                    return root.toString();
                }
                android.app.usage.UsageStatsManager usm =
                        (android.app.usage.UsageStatsManager) getSystemService("usagestats");
                java.util.Calendar c = java.util.Calendar.getInstance();
                c.set(java.util.Calendar.HOUR_OF_DAY, 0);
                c.set(java.util.Calendar.MINUTE, 0);
                c.set(java.util.Calendar.SECOND, 0);
                c.set(java.util.Calendar.MILLISECOND, 0);
                long begin = c.getTimeInMillis();
                if (days > 1) begin -= (long) (days - 1) * 86400000L;
                long end = System.currentTimeMillis();
                java.util.HashMap<String, Long> agg = new java.util.HashMap<String, Long>();
                // ① 系统聚合统计：一次拿到每个应用的前台总时长
                try {
                    java.util.Map<String, android.app.usage.UsageStats> map =
                            usm.queryAndAggregateUsageStats(begin, end);
                    if (map != null) {
                        for (java.util.Map.Entry<String, android.app.usage.UsageStats> en : map.entrySet()) {
                            String p = en.getKey();
                            if (p == null || p.equals(getPackageName()) || p.equals("android")) continue;
                            android.app.usage.UsageStats st = en.getValue();
                            if (st == null) continue;
                            long t = st.getTotalTimeInForeground();
                            if (t > 0) agg.put(p, t);
                        }
                    }
                } catch (Exception ignored) {}
                // ② 事件流自己累加：补上聚合接口漏掉的包（部分 ROM 只给部分应用）
                try {
                    java.util.HashMap<String, Long> open = new java.util.HashMap<String, Long>();
                    android.app.usage.UsageEvents ev = usm.queryEvents(begin, end);
                    android.app.usage.UsageEvents.Event e = new android.app.usage.UsageEvents.Event();
                    int guard = 0;
                    while (ev != null && ev.hasNextEvent() && guard < 20000) {
                        guard++;
                        ev.getNextEvent(e);
                        String p = e.getPackageName();
                        if (p == null || p.equals(getPackageName()) || p.equals("android")) continue;
                        int type = e.getEventType();
                        if (type == 1) {            // MOVE_TO_FOREGROUND / ACTIVITY_RESUMED
                            open.put(p, e.getTimeStamp());
                        } else if (type == 2) {     // MOVE_TO_BACKGROUND / ACTIVITY_PAUSED
                            Long st0 = open.remove(p);
                            if (st0 != null && e.getTimeStamp() > st0) {
                                long d0 = e.getTimeStamp() - st0;
                                Long old = agg.get(p);
                                agg.put(p, old == null ? d0 : Math.max(old, d0));
                            }
                        }
                    }
                    // 还开着的按此刻结算
                    for (java.util.Map.Entry<String, Long> en : open.entrySet()) {
                        long d0 = end - en.getValue();
                        if (d0 > 0) {
                            Long old = agg.get(en.getKey());
                            agg.put(en.getKey(), old == null ? d0 : Math.max(old, d0));
                        }
                    }
                } catch (Exception ignored) {}
                java.util.List<java.util.Map.Entry<String, Long>> sorted =
                        new java.util.ArrayList<java.util.Map.Entry<String, Long>>(agg.entrySet());
                java.util.Collections.sort(sorted,
                        new java.util.Comparator<java.util.Map.Entry<String, Long>>() {
                            @Override public int compare(java.util.Map.Entry<String, Long> a,
                                                         java.util.Map.Entry<String, Long> b) {
                                return Long.compare(b.getValue(), a.getValue());
                            }
                        });
                android.content.pm.PackageManager pm = getPackageManager();
                org.json.JSONArray arr = new org.json.JSONArray();
                for (java.util.Map.Entry<String, Long> e : sorted) {
                    if (e.getValue() < 60000L) continue;
                    if (arr.length() >= 40) break;
                    String label = e.getKey();
                    try {
                        android.content.pm.ApplicationInfo ai =
                                pm.getApplicationInfo(e.getKey(), 0);
                        label = pm.getApplicationLabel(ai).toString();
                    } catch (Exception ex) {
                        label = e.getKey();
                    }
                    org.json.JSONObject o = new org.json.JSONObject();
                    o.put("pkg", e.getKey());
                    o.put("label", label);
                    o.put("ms", e.getValue());
                    arr.put(o);
                }
                root.put("ok", true);
                root.put("items", arr);
                root.put("day", new java.text.SimpleDateFormat("yyyy-MM-dd", java.util.Locale.CHINA)
                        .format(new java.util.Date()));
            } catch (Exception ex) {
                try {
                    root = new org.json.JSONObject();
                    root.put("ok", false);
                    root.put("err", ex.toString());
                } catch (Exception ignored) {}
            }
            return root.toString();
        }

        @JavascriptInterface
        public void setStatusBar(final boolean dark) {
            ui.post(new Runnable() {
                @Override
                public void run() {
                    if (Build.VERSION.SDK_INT >= 21) {
                        Window w = getWindow();
                        int flags = View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR;
                        if (dark) {
                            w.setStatusBarColor(0xFF241A1E);
                            w.setNavigationBarColor(0xFF241A1E);
                        } else {
                            w.setStatusBarColor(0xFFF8E7E1);
                            w.setNavigationBarColor(0xFFFDF6F0);
                            flags |= View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR;
                        }
                        w.getDecorView().setSystemUiVisibility(flags);
                    }
                }
            });
        }

        @JavascriptInterface
        public String listPhotos(int limit) {
            try {
                return MainActivity.this.listPhotos(limit);
            } catch (Exception e) {
                return "[]";
            }
        }

        @JavascriptInterface
        public String storageState() {
            try {
                return mediaState();
            } catch (Exception e) {
                return "none";
            }
        }

        @JavascriptInterface
        public void requestFullMedia() {
            ui.post(new Runnable() {
                @Override
                public void run() {
                    askFullMedia();
                }
            });
        }

        @JavascriptInterface
        public String readPhoto(String id, int maxSize) {
            try {
                return MainActivity.this.readPhoto(id, maxSize);
            } catch (Exception e) {
                return "";
            }
        }

        @JavascriptInterface
        public void takePhoto() {
            ui.post(new Runnable() {
                @Override
                public void run() {
                    startCapture();
                }
            });
        }

        @JavascriptInterface
        public void startLocation() {
            ui.post(new Runnable() {
                @Override
                public void run() {
                    MainActivity.this.startLocation();
                }
            });
        }

        @JavascriptInterface
        public void stopLocation() {
            ui.post(new Runnable() {
                @Override
                public void run() {
                    MainActivity.this.stopLocation();
                }
            });
        }

        @JavascriptInterface
        public void locateOnce() {
            ui.post(new Runnable() {
                @Override
                public void run() {
                    MainActivity.this.locateOnce();
                }
            });
        }

        @JavascriptInterface
        public void openUrl(String url) {
            if (url != null) openExternal(url);
        }

        @JavascriptInterface
        public void downloadAndInstall(String url) {
            ui.post(new Runnable() {
                @Override
                public void run() {
                    MainActivity.this.downloadAndInstall(url);
                }
            });
        }

        @JavascriptInterface
        public void toast(String msg) {
            if (msg != null) MainActivity.this.toast(msg);
        }
    }
}
