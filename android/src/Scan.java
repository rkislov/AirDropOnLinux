package ru.altlinux.phonewake;

import android.app.Activity;
import android.content.Intent;
import android.hardware.Camera;
import android.os.*;
import android.view.*;
import android.widget.*;
import com.google.zxing.*;
import com.google.zxing.common.HybridBinarizer;
import com.google.zxing.qrcode.QRCodeReader;
import java.util.concurrent.*;

@SuppressWarnings("deprecation")
public final class Scan extends Activity implements SurfaceHolder.Callback {
    private SurfaceHolder holder;
    private Camera camera;
    private boolean active;
    private final ExecutorService worker = Executors.newSingleThreadExecutor();

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        FrameLayout screen = new FrameLayout(this);
        SurfaceView preview = new SurfaceView(this);
        screen.addView(preview);
        holder = preview.getHolder();
        holder.addCallback(this);
        TextView hint = new TextView(this);
        hint.setText("Наведите камеру на QR-код\nиз окна «Связки» на компьютере");
        hint.setTextColor(0xffffffff);
        hint.setTextSize(18);
        hint.setPadding(16, 32, 16, 96);
        hint.setBackgroundColor(0xcc102f49);
        hint.setGravity(Gravity.CENTER);
        screen.addView(hint, new FrameLayout.LayoutParams(-1, -2, Gravity.BOTTOM));
        setContentView(screen);
    }

    private void start() {
        if (!active || camera != null || !holder.getSurface().isValid()) return;
        try {
            camera = Camera.open();
            Camera.Parameters params = camera.getParameters();
            int score = Integer.MAX_VALUE;
            for (Camera.Size s : params.getSupportedPreviewSizes()) {
                int diff = Math.abs(s.width - 1280) + Math.abs(s.height - 720);
                if (diff < score) { params.setPreviewSize(s.width, s.height); score = diff; }
            }
            if (params.getSupportedFocusModes().contains(Camera.Parameters.FOCUS_MODE_CONTINUOUS_PICTURE))
                params.setFocusMode(Camera.Parameters.FOCUS_MODE_CONTINUOUS_PICTURE);
            camera.setParameters(params);
            Camera.CameraInfo info = new Camera.CameraInfo();
            Camera.getCameraInfo(0, info);
            camera.setDisplayOrientation((info.orientation - 90 * getDisplay().getRotation() + 360) % 360);
            camera.setPreviewDisplay(holder);
            camera.startPreview();
            next();
        } catch (Exception e) {
            Toast.makeText(this, "Камера недоступна. Выберите ПК вручную.", Toast.LENGTH_LONG).show();
            finish();
        }
    }

    private void next() {
        if (camera == null || !active) return;
        camera.setOneShotPreviewCallback((frame, source) -> {
            if (source != camera || frame == null) return;
            Camera.Size size = source.getParameters().getPreviewSize();
            worker.execute(() -> {
                try {
                    LuminanceSource image = new PlanarYUVLuminanceSource(frame, size.width, size.height,
                            0, 0, size.width, size.height, false);
                    String qr = new QRCodeReader().decode(new BinaryBitmap(new HybridBinarizer(image))).getText();
                    runOnUiThread(() -> {
                        if (source != camera) return;
                        setResult(RESULT_OK, new Intent().putExtra("qr", qr));
                        finish();
                    });
                } catch (Exception ignored) {
                    runOnUiThread(() -> { if (source == camera) next(); });
                }
            });
        });
    }

    private void release() {
        if (camera != null) { camera.release(); camera = null; }
    }

    @Override protected void onResume() { super.onResume(); active = true; start(); }
    @Override protected void onPause() { active = false; release(); super.onPause(); }
    @Override protected void onDestroy() { worker.shutdownNow(); super.onDestroy(); }
    public void surfaceCreated(SurfaceHolder h) { start(); }
    public void surfaceChanged(SurfaceHolder h, int f, int w, int height) {}
    public void surfaceDestroyed(SurfaceHolder h) { release(); }
}
