package com.eonest.app;

import android.app.PendingIntent;
import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProvider;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.RectF;
import android.os.Bundle;
import android.widget.RemoteViews;

/**
 * 与安时册桌面小组件（1.3.18）：三种尺寸共用一套数据、配色与圆角。
 *
 * 相对 1.3.17 的变化：
 *  - 圆角方块：背景与照片都在 App 侧裁成圆角位图（RemoteViews 不能设圆角）。
 *  - 内容可自定义：mode = text（天数/清单文字）或 photo（一张照片）。
 *  - 配色仍由前端写进 eonest_widget 偏好。
 */
public abstract class EonestWidgetBase extends AppWidgetProvider {

    public static final String PREFS = "eonest_widget";
    public static final String PHOTO_FILE = "widget_photo.png";

    /** 1=1x2 小卡 2=2x2 方卡 3=2x3 长卡 */
    protected abstract int variant();

    protected static int layoutOf(int v) {
        if (v == 2) return R.layout.widget_eonest_2;
        if (v == 3) return R.layout.widget_eonest_3;
        return R.layout.widget_eonest_1;
    }

    public static int colorOf(SharedPreferences sp, String key, int def) {
        String s = sp.getString(key, "");
        if (s == null || s.isEmpty()) return def;
        try { return Color.parseColor(s); } catch (Exception e) { return def; }
    }

    /** 刷新所有尺寸的小组件 */
    public static void refreshAll(Context c) {
        AppWidgetManager m = AppWidgetManager.getInstance(c);
        try { refreshClass(c, m, EonestWidget1.class, 1); } catch (Exception ignored) {}
        try { refreshClass(c, m, EonestWidget2.class, 2); } catch (Exception ignored) {}
        try { refreshClass(c, m, EonestWidget3.class, 3); } catch (Exception ignored) {}
    }

    static void refreshClass(Context c, AppWidgetManager m, Class<?> cls, int v) {
        int[] ids = m.getAppWidgetIds(new ComponentName(c, cls));
        for (int id : ids) refreshOne(c, m, id, v);
    }

    // ------------------------------------------------------------------
    // 圆角位图
    // ------------------------------------------------------------------
    static Bitmap roundRectBitmap(Bitmap src, float radiusPx) {
        if (src == null) return null;
        int w = src.getWidth(), h = src.getHeight();
        Bitmap out = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888);
        Canvas cv = new Canvas(out);
        Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
        p.setColor(Color.WHITE);
        cv.drawRoundRect(new RectF(0, 0, w, h), radiusPx, radiusPx, p);
        p.setXfermode(new android.graphics.PorterDuffXfermode(android.graphics.PorterDuff.Mode.SRC_IN));
        cv.drawBitmap(src, 0, 0, p);
        return out;
    }

    /** 纯色圆角底 */
    static Bitmap roundColor(int w, int h, int color, float radiusPx) {
        if (w <= 0) w = 400;
        if (h <= 0) h = 240;
        Bitmap out = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888);
        Canvas cv = new Canvas(out);
        Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
        p.setColor(color);
        cv.drawRoundRect(new RectF(0, 0, w, h), radiusPx, radiusPx, p);
        return out;
    }

    static Bitmap decodeScaled(java.io.File f, int w, int h) {
        try {
            BitmapFactory.Options o = new BitmapFactory.Options();
            o.inJustDecodeBounds = true;
            BitmapFactory.decodeFile(f.getAbsolutePath(), o);
            int sw = o.outWidth, sh = o.outHeight;
            int sample = 1;
            while (sw / (sample * 2) >= w && sh / (sample * 2) >= h) sample *= 2;
            BitmapFactory.Options o2 = new BitmapFactory.Options();
            o2.inSampleSize = sample;
            return BitmapFactory.decodeFile(f.getAbsolutePath(), o2);
        } catch (Throwable t) {
            return null;
        }
    }

    static int widgetWidth(Context c, AppWidgetManager m, int id) {
        float d = c.getResources().getDisplayMetrics().density;
        int dp = 140;
        try {
            Bundle o = m.getAppWidgetOptions(id);
            int minW = o.getInt(AppWidgetManager.OPTION_APPWIDGET_MIN_WIDTH, 0);
            if (minW > 0) dp = minW;
        } catch (Throwable ignored) {}
        int px = (int) (dp * d);
        return Math.max(160, Math.min(1200, px));
    }

    public static void refreshOne(Context c, AppWidgetManager m, int id, int v) {
        Context app = c.getApplicationContext();
        SharedPreferences sp = app.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        String title = sp.getString("title", "与安时册");
        String days = sp.getString("days", "");
        String sub = sp.getString("sub", "点开看看今天");
        String mode = sp.getString("mode", "text");
        if (title == null || title.isEmpty()) title = "与安时册";
        if (days == null || days.isEmpty()) days = "在一起";
        if (sub == null || sub.isEmpty()) sub = "点开看看今天";

        int bg = colorOf(sp, "bg", 0xFFFFF7EE);
        int tx = colorOf(sp, "text", 0xFF221D1F);
        int ac = colorOf(sp, "accent", 0xFFB35D78);

        float d = app.getResources().getDisplayMetrics().density;
        int w = widgetWidth(app, m, id);
        int h = (int) (w * (v == 3 ? 1.35f : (v == 2 ? 1f : 0.52f)));
        float radius = sp.getInt("radius", 18) * d;

        RemoteViews rv = new RemoteViews(app.getPackageName(), layoutOf(v));
        try { rv.setImageViewBitmap(R.id.wg_bg_img, roundColor(w, h, bg, radius)); } catch (Throwable ignored) {}
        try { rv.setViewVisibility(R.id.wg_photo, android.view.View.GONE); } catch (Throwable ignored) {}

        if ("photo".equals(mode)) {
            java.io.File f = new java.io.File(app.getFilesDir(), PHOTO_FILE);
            if (f.exists()) {
                Bitmap p = decodeScaled(f, w, h);
                if (p != null) {
                    try {
                        rv.setImageViewBitmap(R.id.wg_photo, roundRectBitmap(p, radius));
                        rv.setViewVisibility(R.id.wg_photo, android.view.View.VISIBLE);
                    } catch (Throwable ignored) {}
                }
            }
        }

        rv.setTextViewText(R.id.wg_title, title);
        rv.setTextViewText(R.id.wg_days, days);
        rv.setTextViewText(R.id.wg_sub, sub);
        rv.setTextColor(R.id.wg_title, ac);
        rv.setTextColor(R.id.wg_days, tx);
        rv.setTextColor(R.id.wg_sub, tx);

        Intent it = new Intent(app, MainActivity.class);
        it.setFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP);
        PendingIntent pi = PendingIntent.getActivity(app, 0, it,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        rv.setOnClickPendingIntent(R.id.wg_root, pi);
        try { m.updateAppWidget(id, rv); } catch (Exception ignored) {}
    }

    @Override
    public void onUpdate(Context c, AppWidgetManager m, int[] ids) {
        int v = variant();
        for (int id : ids) refreshOne(c, m, id, v);
    }

    @Override
    public void onEnabled(Context c) { refreshAll(c); }

    @Override
    public void onAppWidgetOptionsChanged(Context c, AppWidgetManager m, int id, Bundle o) {
        try { refreshOne(c, m, id, variant()); } catch (Throwable ignored) {}
    }
}
