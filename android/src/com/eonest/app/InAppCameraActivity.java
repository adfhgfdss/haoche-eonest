package com.eonest.app;

import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.hardware.Camera;
import android.net.Uri;
import android.os.Bundle;
import android.view.Gravity;
import android.view.Surface;
import android.view.SurfaceHolder;
import android.view.SurfaceView;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.view.WindowManager;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;

import java.io.OutputStream;
import java.util.List;

/**
 * 应用内相机：系统里没有相机 App（或系统相机打不开）时兜底。
 * 只做一件事——预览 + 拍一张，JPEG 直接写进传进来的 Uri（相册条目或缓存文件）。
 */
@SuppressWarnings("deprecation")
public class InAppCameraActivity extends Activity
        implements SurfaceHolder.Callback, Camera.PictureCallback {

    private static final String EXTRA_URI = "out_uri";

    private Camera camera;
    private SurfaceView preview;
    private Uri outUri;
    private boolean taking;
    private boolean opened;

    public static void start(Activity from, Uri out, int req) {
        Intent i = new Intent(from, InAppCameraActivity.class);
        if (out != null) i.putExtra(EXTRA_URI, out.toString());
        from.startActivityForResult(i, req);
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        requestWindowFeature(Window.FEATURE_NO_TITLE);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        String s = getIntent().getStringExtra(EXTRA_URI);
        if (s != null) outUri = Uri.parse(s);

        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(Color.BLACK);

        preview = new SurfaceView(this);
        preview.getHolder().addCallback(this);
        preview.getHolder().setType(SurfaceHolder.SURFACE_TYPE_PUSH_BUFFERS);
        root.addView(preview, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));

        /* 顶部：取消 + 提示 */
        LinearLayout top = new LinearLayout(this);
        top.setOrientation(LinearLayout.HORIZONTAL);
        top.setGravity(Gravity.CENTER_VERTICAL);
        top.setPadding(dp(14), dp(38), dp(14), dp(10));
        TextView cancel = new TextView(this);
        cancel.setText("取消");
        cancel.setTextColor(Color.WHITE);
        cancel.setTextSize(15);
        cancel.setPadding(dp(10), dp(8), dp(14), dp(8));
        cancel.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                setResult(RESULT_CANCELED);
                finish();
            }
        });
        top.addView(cancel);
        TextView tip = new TextView(this);
        tip.setText("应用内相机");
        tip.setTextColor(0xCCFFFFFF);
        tip.setTextSize(13);
        tip.setGravity(Gravity.CENTER);
        LinearLayout.LayoutParams tlp = new LinearLayout.LayoutParams(0,
                ViewGroup.LayoutParams.WRAP_CONTENT, 1f);
        top.addView(tip, tlp);
        root.addView(top, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT,
                Gravity.TOP));

        /* 底部：快门 */
        FrameLayout bottom = new FrameLayout(this);
        bottom.setPadding(0, 0, 0, dp(38));
        View shutter = new View(this);
        shutter.setBackground(makeShutter());
        shutter.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                shoot();
            }
        });
        FrameLayout.LayoutParams slp = new FrameLayout.LayoutParams(dp(74), dp(74), Gravity.CENTER);
        bottom.addView(shutter, slp);
        root.addView(bottom, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, dp(150), Gravity.BOTTOM));

        setContentView(root);
    }

    private android.graphics.drawable.Drawable makeShutter() {
        android.graphics.drawable.GradientDrawable g = new android.graphics.drawable.GradientDrawable();
        g.setShape(android.graphics.drawable.GradientDrawable.OVAL);
        g.setColor(Color.WHITE);
        g.setStroke(dp(4), 0x66FFFFFF);
        return g;
    }

    private int dp(int v) {
        return Math.round(getResources().getDisplayMetrics().density * v);
    }

    /* ---------- 预览 ---------- */

    @Override
    public void surfaceCreated(SurfaceHolder holder) {
        openCamera(holder);
    }

    @Override
    public void surfaceChanged(SurfaceHolder holder, int format, int width, int height) {
        if (camera == null) return;
        try {
            Camera.Parameters p = camera.getParameters();
            Camera.Size best = pickSize(p.getSupportedPreviewSizes(), width, height);
            if (best != null) {
                p.setPreviewSize(best.width, best.height);
            }
            List<String> focus = p.getSupportedFocusModes();
            if (focus != null && focus.contains(Camera.Parameters.FOCUS_MODE_CONTINUOUS_PICTURE)) {
                p.setFocusMode(Camera.Parameters.FOCUS_MODE_CONTINUOUS_PICTURE);
            }
            p.setPictureFormat(android.graphics.ImageFormat.JPEG);
            camera.setParameters(p);
            camera.setDisplayOrientation(displayDegrees());
            camera.startPreview();
        } catch (Exception ignored) {
        }
    }

    @Override
    public void surfaceDestroyed(SurfaceHolder holder) {
        releaseCamera();
    }

    private void openCamera(SurfaceHolder holder) {
        if (opened) return;
        opened = true;
        if (checkSelfPermission(android.Manifest.permission.CAMERA)
                != PackageManager.PERMISSION_GRANTED) {
            setResult(RESULT_CANCELED);
            finish();
            return;
        }
        try {
            camera = Camera.open();
        } catch (Exception e) {
            camera = null;
        }
        if (camera == null) {
            setResult(RESULT_CANCELED);
            finish();
            return;
        }
        try {
            camera.setPreviewDisplay(holder);
        } catch (Exception ignored) {
        }
    }

    private Camera.Size pickSize(List<Camera.Size> sizes, int w, int h) {
        if (sizes == null || sizes.isEmpty()) return null;
        double target = (double) Math.max(w, h) / Math.max(1, Math.min(w, h));
        Camera.Size best = sizes.get(0);
        double bestDiff = 1e9;
        for (Camera.Size s : sizes) {
            if (s.width > 1920) continue;
            double r = (double) Math.max(s.width, s.height) / Math.max(1, Math.min(s.width, s.height));
            double diff = Math.abs(r - target) * 1000 + Math.abs(s.width - 1280) * 0.05;
            if (diff < bestDiff) {
                bestDiff = diff;
                best = s;
            }
        }
        return best;
    }

    private int displayDegrees() {
        try {
            Camera.CameraInfo info = new Camera.CameraInfo();
            Camera.getCameraInfo(0, info);
            int rotation = getWindowManager().getDefaultDisplay().getRotation();
            int degrees = 0;
            switch (rotation) {
                case Surface.ROTATION_90:
                    degrees = 90;
                    break;
                case Surface.ROTATION_180:
                    degrees = 180;
                    break;
                case Surface.ROTATION_270:
                    degrees = 270;
                    break;
                default:
                    break;
            }
            if (info.facing == Camera.CameraInfo.CAMERA_FACING_FRONT) {
                return (360 - ((info.orientation + degrees) % 360)) % 360;
            }
            return (info.orientation - degrees + 360) % 360;
        } catch (Exception e) {
            return 90;
        }
    }

    private void shoot() {
        if (camera == null || taking) return;
        taking = true;
        try {
            camera.takePicture(null, null, this);
        } catch (Exception e) {
            taking = false;
            setResult(RESULT_CANCELED);
            finish();
        }
    }

    @Override
    public void onPictureTaken(byte[] data, Camera cam) {
        boolean ok = false;
        if (outUri != null && data != null) {
            OutputStream os = null;
            try {
                os = getContentResolver().openOutputStream(outUri);
                if (os != null) {
                    os.write(data);
                    os.flush();
                    ok = true;
                }
            } catch (Exception ignored) {
            } finally {
                try {
                    if (os != null) os.close();
                } catch (Exception ignored) {
                }
            }
        }
        setResult(ok ? RESULT_OK : RESULT_CANCELED);
        finish();
    }

    private void releaseCamera() {
        if (camera != null) {
            try {
                camera.stopPreview();
            } catch (Exception ignored) {
            }
            try {
                camera.release();
            } catch (Exception ignored) {
            }
            camera = null;
        }
    }

    @Override
    protected void onPause() {
        super.onPause();
        releaseCamera();
    }

    @Override
    protected void onDestroy() {
        releaseCamera();
        super.onDestroy();
    }
}
