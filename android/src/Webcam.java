package ru.altlinux.phonewake;

import android.app.*;
import android.bluetooth.*;
import android.content.pm.PackageManager;
import android.graphics.*;
import android.hardware.Camera;
import android.os.*;
import android.view.*;
import android.widget.*;
import java.io.*;
import java.util.UUID;
import java.util.concurrent.*;

@SuppressWarnings("deprecation")
public final class Webcam extends Activity implements SurfaceHolder.Callback {
    private static final UUID SERVICE = UUID.fromString("fb1270be-9003-4814-abe1-b11d209570b3");
    private SurfaceHolder holder;
    private Camera camera;
    private TextView status;
    private Button toggle, flip;
    private volatile Session active;
    private int lens;
    private boolean resumed;

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        LinearLayout panel = new LinearLayout(this);
        panel.setOrientation(LinearLayout.VERTICAL);
        panel.setBackgroundColor(0xff102f49);
        panel.setPadding(32, 112, 32, 106);
        status = new TextView(this);
        status.setTextColor(Color.WHITE);
        status.setTextSize(18);
        status.setText("Веб-камера · " + Boot.selected(this) + "\nНачните трансляцию и подключитесь с ПК.");
        panel.addView(status);
        SurfaceView preview = new SurfaceView(this);
        holder = preview.getHolder();
        holder.addCallback(this);
        panel.addView(preview, new LinearLayout.LayoutParams(-1, 0, 1));
        flip = new Button(this);
        flip.setText("Сменить камеру");
        flip.setOnClickListener(v -> {
            int count = Camera.getNumberOfCameras();
            if (count > 1) { lens = (lens + 1) % count; release(); preview(); }
        });
        panel.addView(flip);
        toggle = new Button(this);
        toggle.setText("Начать трансляцию");
        toggle.setOnClickListener(v -> {
            if (active != null) { stop("Трансляция остановлена"); return; }
            preview();
            if (camera == null) return;
            Session session = new Session();
            active = session;
            flip.setEnabled(false);
            toggle.setText("Остановить трансляцию");
            getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
            new Thread(session, "SvyazkaVideo").start();
        });
        panel.addView(toggle);
        setContentView(panel);
        if (!permitted()) requestPermissions(new String[]{android.Manifest.permission.CAMERA}, 1);
    }

    private boolean permitted() {
        return checkSelfPermission(android.Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED;
    }

    @Override public void onRequestPermissionsResult(int code, String[] names, int[] results) {
        super.onRequestPermissionsResult(code, names, results);
        if (!permitted()) { Toast.makeText(this, "Нет доступа к камере", Toast.LENGTH_LONG).show(); finish(); }
        else preview();
    }

    private Camera.Size previewSize;
    private int rotation;
    private void preview() {
        if (!resumed || camera != null || !holder.getSurface().isValid() || !permitted()) return;
        try {
            camera = Camera.open(lens);
            Camera.Parameters params = camera.getParameters();
            int score = Integer.MAX_VALUE;
            for (Camera.Size size : params.getSupportedPreviewSizes()) {
                if (size.width > 1280 || size.height > 960) continue;
                int diff = Math.abs(size.width - 640) + Math.abs(size.height - 480);
                if (diff < score) { params.setPreviewSize(size.width, size.height); score = diff; }
            }
            if (score == Integer.MAX_VALUE) throw new IOException();
            params.setPreviewFormat(ImageFormat.NV21);
            if (params.getSupportedFocusModes().contains(Camera.Parameters.FOCUS_MODE_CONTINUOUS_VIDEO))
                params.setFocusMode(Camera.Parameters.FOCUS_MODE_CONTINUOUS_VIDEO);
            camera.setParameters(params);
            previewSize = params.getPreviewSize();
            Camera.CameraInfo info = new Camera.CameraInfo();
            Camera.getCameraInfo(lens, info);
            boolean front = info.facing == Camera.CameraInfo.CAMERA_FACING_FRONT;
            int angle = 90 * getDisplay().getRotation();
            rotation = (info.orientation + (front ? angle : -angle) + 360) % 360;
            camera.setDisplayOrientation(front ? (360 - rotation) % 360 : rotation);
            camera.setPreviewDisplay(holder);
            camera.setErrorCallback((code, source) -> {
                if (camera == source) { release(); status.setText("Камера отключена"); }
            });
            camera.startPreview();
            flip.setEnabled(Camera.getNumberOfCameras() > 1);
        } catch (IOException | RuntimeException e) {
            release();
            status.setText("Камера недоступна. Закройте другие приложения камеры.");
        }
    }

    private final class Session implements Runnable {
        final String peer = Boot.selected(Webcam.this);
        final ArrayBlockingQueue<byte[]> frames = new ArrayBlockingQueue<>(1);
        final Camera.Size size = previewSize;
        final int turns = rotation / 90;
        volatile BluetoothServerSocket listener;
        volatile BluetoothSocket client;

        void cancel() {
            frames.offer(new byte[0]);
            try { if (listener != null) listener.close(); } catch (IOException ignored) {}
            try { if (client != null) client.close(); } catch (IOException ignored) {}
        }

        boolean ready() {
            return active == this && peer != null && peer.equals(Boot.selected(Webcam.this))
                    && !getSystemService(KeyguardManager.class).isDeviceLocked();
        }

        void message(String line) {
            runOnUiThread(() -> { if (active == this) status.setText(line); });
        }

        public void run() {
            String end = "Связь прервана. Запустите трансляцию заново.";
            try {
                BluetoothAdapter adapter = getSystemService(BluetoothManager.class).getAdapter();
                try (BluetoothServerSocket server = adapter.listenUsingRfcommWithServiceRecord("Svyazka Video", SERVICE)) {
                    listener = server;
                    message("Ожидание ПК · " + peer + "\nВ «Связке» откройте «Веб-камера» → «Подключить».");
                    if (!ready()) return;
                    client = server.accept(120000);
                }
                BluetoothDevice pc = client.getRemoteDevice();
                if (!ready() || !pc.getAddress().equals(peer) || pc.getBondState() != BluetoothDevice.BOND_BONDED) return;
                DataInputStream input = new DataInputStream(client.getInputStream());
                Handler deadline = new Handler(Looper.getMainLooper());
                deadline.postDelayed(this::cancel, 15000);
                try {
                    if (input.readInt() != 0x53564331) return;
                } finally { deadline.removeCallbacksAndMessages(null); }
                try (FileLink link = new FileLink(input, client.getOutputStream())) {
                    link.negotiate(FileSpeed.address(Webcam.this), null);
                    String last = "";
                    while (ready()) {
                        if (!last.equals(link.transport())) {
                            last = link.transport();
                            message("Идёт трансляция · " + last + "\n" + peer + " · без звука");
                        }
                        runOnUiThread(() -> {
                            if (active == this && camera != null)
                                camera.setOneShotPreviewCallback((raw, source) -> {
                                    if (active == this && raw != null) frames.offer(raw);
                                });
                        });
                        byte[] raw = frames.poll(4, TimeUnit.SECONDS);
                        if (!ready() || raw == null || raw.length == 0) break;
                        YuvImage image = new YuvImage(raw, ImageFormat.NV21, size.width, size.height, null);
                        ByteArrayOutputStream data = new ByteArrayOutputStream();
                        data.write(turns);
                        if (!image.compressToJpeg(new Rect(0, 0, size.width, size.height), link.fast() ? 78 : 48, data)
                                || data.size() > FileLink.BLOCK) throw new IOException();
                        if (!ready()) break;
                        link.send(data.toByteArray(), data.size());
                        if (input.read() != 'K') break;
                    }
                    end = "Трансляция завершена";
                }
            } catch (IOException | InterruptedException | RuntimeException ignored) {
                // Screen lock, timeout and disconnect all require an explicit restart.
            } finally {
                cancel();
                final String message = end;
                runOnUiThread(() -> { if (active == this) stop(message); });
            }
        }
    }

    private void stop(String line) {
        Session session = active;
        active = null;
        if (session != null) session.cancel();
        getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        toggle.setText("Начать трансляцию");
        flip.setEnabled(true);
        status.setText(line);
    }

    private void release() {
        if (active != null) stop("Трансляция остановлена");
        if (camera != null) { camera.release(); camera = null; }
    }

    @Override protected void onResume() { super.onResume(); resumed = true; preview(); }
    @Override protected void onPause() { resumed = false; release(); super.onPause(); }
    public void surfaceCreated(SurfaceHolder h) { preview(); }
    public void surfaceChanged(SurfaceHolder h, int f, int w, int height) {}
    public void surfaceDestroyed(SurfaceHolder h) { release(); }
}
