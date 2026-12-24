package com.eonest.app;

import android.app.Activity;
import android.content.ContentValues;
import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.net.Uri;
import android.os.Build;
import android.os.Environment;
import android.os.Handler;
import android.provider.MediaStore;
import android.widget.Toast;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;

/** 1.3.17：把共享相册里的照片存进系统相册 */
public class PhotoSaver {

    public static void save(final Activity act, final String url, final String token, final Handler ui) {
        new Thread(new Runnable() {
            @Override
            public void run() {
                String msg;
                try {
                    byte[] data = fetch(url, token, 0);
                    if (data == null || data.length < 32) {
                        msg = "这张图没取到";
                    } else {
                        insert(act.getApplicationContext(), data);
                        msg = "已存进相册";
                    }
                } catch (Exception e) {
                    msg = "保存失败，换一张试试";
                }
                final String m = msg;
                ui.post(new Runnable() {
                    @Override
                    public void run() {
                        Toast.makeText(act, m, Toast.LENGTH_SHORT).show();
                    }
                });
            }
        }).start();
    }

    static byte[] fetch(String url, String token, int depth) throws Exception {
        if (depth > 3) return null;
        HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
        c.setConnectTimeout(15000);
        c.setReadTimeout(30000);
        c.setInstanceFollowRedirects(false);
        c.setRequestProperty("Accept", "image/*");
        if (token != null && !token.isEmpty()) {
            c.setRequestProperty("Authorization", "Bearer " + token);
        }
        int code = c.getResponseCode();
        if (code == 301 || code == 302 || code == 303 || code == 307 || code == 308) {
            String loc = c.getHeaderField("Location");
            c.disconnect();
            if (loc == null) return null;
            if (loc.startsWith("/")) {
                URL base = new URL(url);
                loc = base.getProtocol() + "://" + base.getHost()
                        + (base.getPort() > 0 ? ":" + base.getPort() : "") + loc;
            }
            return fetch(loc, token, depth + 1);
        }
        if (code != 200) { c.disconnect(); return null; }
        InputStream in = c.getInputStream();
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] buf = new byte[8192];
        int n;
        while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
        in.close();
        c.disconnect();
        return out.toByteArray();
    }

    static void insert(Context ctx, byte[] data) throws Exception {
        String name = "eonest-" + System.currentTimeMillis() + ".jpg";
        Bitmap bmp = BitmapFactory.decodeByteArray(data, 0, data.length);
        String mime = "image/jpeg";
        if (bmp != null) {
            ByteArrayOutputStream bos = new ByteArrayOutputStream();
            bmp.compress(Bitmap.CompressFormat.JPEG, 92, bos);
            data = bos.toByteArray();
        }
        if (Build.VERSION.SDK_INT >= 29) {
            ContentValues v = new ContentValues();
            v.put(MediaStore.Images.Media.DISPLAY_NAME, name);
            v.put(MediaStore.Images.Media.MIME_TYPE, mime);
            v.put(MediaStore.Images.Media.RELATIVE_PATH, Environment.DIRECTORY_PICTURES + "/与安时册");
            v.put(MediaStore.Images.Media.IS_PENDING, 1);
            Uri u = ctx.getContentResolver().insert(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, v);
            if (u == null) throw new Exception("no uri");
            OutputStream os = ctx.getContentResolver().openOutputStream(u);
            os.write(data);
            os.close();
            v.clear();
            v.put(MediaStore.Images.Media.IS_PENDING, 0);
            ctx.getContentResolver().update(u, v, null, null);
        } else {
            File dir = new File(Environment.getExternalStoragePublicDirectory(
                    Environment.DIRECTORY_PICTURES), "与安时册");
            if (!dir.exists()) dir.mkdirs();
            File f = new File(dir, name);
            FileOutputStream fos = new FileOutputStream(f);
            fos.write(data);
            fos.close();
            ContentValues v = new ContentValues();
            v.put(MediaStore.Images.Media.DATA, f.getAbsolutePath());
            v.put(MediaStore.Images.Media.DISPLAY_NAME, name);
            v.put(MediaStore.Images.Media.MIME_TYPE, mime);
            ctx.getContentResolver().insert(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, v);
        }
    }
}
