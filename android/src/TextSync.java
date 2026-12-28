package ru.altlinux.phonewake;

import android.app.*;
import android.bluetooth.*;
import android.content.*;
import android.graphics.*;
import android.net.Uri;
import android.os.*;
import android.widget.*;
import java.io.*;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.security.*;
import java.util.Arrays;

public final class TextSync extends Activity {
    static final int MAGIC = 0x504c4354, IMAGE = 0x504c4349, HANDOFF = 0x53564831;
    static final int LIMIT = 4 * 1024 * 1024;
    private static volatile byte[] previous;
    private ClipboardManager clipboard;
    private TextView status;
    private CheckBox live;
    private String address;
    private boolean sending, pending;
    private volatile boolean automatic;
    private final ClipboardManager.OnPrimaryClipChangedListener listener = () -> transmit(false, false);

    private static byte[] hash(byte[] bytes) {
        try { return MessageDigest.getInstance("SHA-256").digest(bytes); }
        catch (NoSuchAlgorithmException e) { throw new AssertionError(e); }
    }

    static boolean allowed(Context c, String peer, int type) {
        return peer != null && peer.equals(Boot.selected(c))
                && !c.getSystemService(KeyguardManager.class).isDeviceLocked()
                && (type == HANDOFF || peer.equals(Boot.settings(c)
                    .getString(type == IMAGE ? "images" : "clipboard", null)));
    }

    private static byte[] encode(Bitmap bitmap) throws IOException {
        try {
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            if (!bitmap.compress(Bitmap.CompressFormat.PNG, 100, out) || out.size() > LIMIT)
                throw new IOException("PNG больше 4 МиБ. Отправьте изображение как файл.");
            return out.toByteArray();
        } finally { bitmap.recycle(); }
    }

    static byte[] image(Context c, Uri uri) throws IOException {
        if (!"content".equals(uri.getScheme())) throw new IOException("Недоступное изображение");
        return encode(ImageDecoder.decodeBitmap(ImageDecoder.createSource(c.getContentResolver(), uri),
                (decoder, info, source) -> {
                    int edge = Math.max(info.getSize().getWidth(), info.getSize().getHeight());
                    if (edge > 2048) decoder.setTargetSampleSize(1 + (edge - 1) / 2048);
                    decoder.setAllocator(ImageDecoder.ALLOCATOR_SOFTWARE);
                }));
    }

    static void receive(Context c, String peer, int type, InputStream input, OutputStream output) throws IOException {
        DataInputStream in = new DataInputStream(input);
        boolean png = type == IMAGE;
        int n = png ? in.readInt() : in.readUnsignedShort();
        if (n <= 0 || n > LIMIT) throw new IOException();
        byte[] raw = new byte[n];
        in.readFully(raw);
        if (!allowed(c, peer, type)) { output.write('N'); return; }
        ClipData clip;
        if (png) {
            BitmapFactory.Options opts = new BitmapFactory.Options();
            opts.inJustDecodeBounds = true;
            BitmapFactory.decodeByteArray(raw, 0, n, opts);
            if (!"image/png".equals(opts.outMimeType) || opts.outWidth < 1 || opts.outHeight < 1
                    || opts.outWidth > 2048 || opts.outHeight > 2048) throw new IOException();
            Bitmap bitmap = BitmapFactory.decodeByteArray(raw, 0, n);
            if (bitmap == null) throw new IOException();
            clip = ClipProvider.publish(peer, encode(bitmap));
        } else {
            String value = StandardCharsets.UTF_8.newDecoder().decode(ByteBuffer.wrap(raw)).toString();
            if (value.indexOf(0) >= 0) throw new IOException();
            clip = ClipData.newPlainText("Связка", value);
            ClipProvider.clear();
        }
        if (!allowed(c, peer, type)) { ClipProvider.clear(); output.write('N'); return; }
        previous = hash(raw);
        c.getSystemService(ClipboardManager.class).setPrimaryClip(clip);
        output.write('K');
        output.flush();
    }

    static void send(Activity c, String peer, int type, byte[] raw) throws IOException {
        if (raw.length == 0 || raw.length > (type == IMAGE ? LIMIT : 65535))
            throw new IOException("Проверьте размер текста или изображения");
        BluetoothDevice pc = c.getSystemService(BluetoothManager.class).getAdapter().getRemoteDevice(peer);
        if (pc.getBondState() != BluetoothDevice.BOND_BONDED || !allowed(c, peer, type))
            throw new IOException("Проверьте сопряжение и разрешения буфера");
        Handler timer = new Handler(Looper.getMainLooper());
        try (BluetoothSocket socket = pc.createRfcommSocketToServiceRecord(FileProtocol.DESKTOP)) {
            timer.postDelayed(() -> { try { socket.close(); } catch (IOException ignored) {} }, 65000);
            socket.connect();
            if (c.isFinishing() || c.isDestroyed() || !allowed(c, peer, type)) throw new IOException();
            DataOutputStream out = new DataOutputStream(socket.getOutputStream());
            out.writeInt(type);
            if (type == IMAGE) out.writeInt(raw.length); else out.writeShort(raw.length);
            out.write(raw);
            out.flush();
            if (socket.getInputStream().read() != 'K') throw new IOException("ПК не принял запрос");
        } finally { timer.removeCallbacksAndMessages(null); }
    }

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        address = Boot.selected(this);
        clipboard = getSystemService(ClipboardManager.class);
        LinearLayout panel = new LinearLayout(this);
        panel.setOrientation(LinearLayout.VERTICAL);
        panel.setPadding(40, 130, 40, 80);
        status = new TextView(this);
        status.setTextSize(18);
        status.setText("Буфер обмена · " + address + "\nСкопируйте текст или картинку и вернитесь сюда. Не отправляйте пароли и коды.");
        panel.addView(status);
        Button share = new Button(this);
        share.setText("Скопировать на ПК");
        share.setOnClickListener(v -> transmit(true, false));
        panel.addView(share);
        live = new CheckBox(this);
        live.setText("Передавать новое при возврате на этот экран");
        live.setOnCheckedChangeListener((v, on) -> {
            automatic = on;
            if (on) transmit(false, true);
        });
        panel.addView(live);
        ScrollView scroll = new ScrollView(this);
        scroll.addView(panel);
        setContentView(scroll);
    }

    @Override public void onWindowFocusChanged(boolean focused) {
        super.onWindowFocusChanged(focused);
        clipboard.removePrimaryClipChangedListener(listener);
        if (focused) {
            clipboard.addPrimaryClipChangedListener(listener);
            transmit(false, false);
        }
    }

    @Override protected void onDestroy() {
        automatic = false;
        clipboard.removePrimaryClipChangedListener(listener);
        super.onDestroy();
    }

    private void transmit(boolean manual, boolean baseline) {
        if (!hasWindowFocus() || (!manual && !live.isChecked())) return;
        if (sending) { pending = true; return; }
        ClipData data = clipboard.getPrimaryClip();
        PersistableBundle extras = data == null ? null : data.getDescription().getExtras();
        if (data == null || data.getItemCount() == 0 ||
                (extras != null && extras.getBoolean("android.content.extra.IS_SENSITIVE", false))) {
            if (manual) status.setText("Буфер пуст или содержит защищённые данные");
            return;
        }
        ClipData.Item item = data.getItemAt(0);
        Uri uri = item.getUri();
        boolean png = uri != null && data.getDescription().hasMimeType("image/*");
        int type = png ? IMAGE : MAGIC;
        if (png && ClipProvider.AUTHORITY.equals(uri.getAuthority())) {
            if (manual) status.setText("Картинка уже получена с ПК");
            return;
        }
        if (!allowed(this, address, type)) {
            if (manual) status.setText("Разрешите этот тип обмена в настройках «Связки»");
            return;
        }
        String text = item.getText() == null ? "" : item.getText().toString();
        if (!png && (text.isEmpty() || text.indexOf(0) >= 0 || text.length() > 65535)) {
            if (manual) status.setText("Нужен текст до 65535 байт или картинка");
            return;
        }
        sending = true;
        new Thread(() -> {
            try {
                byte[] raw = png ? image(this, uri) : text.getBytes(StandardCharsets.UTF_8);
                byte[] digest = hash(raw);
                if (baseline) { previous = digest; return; }
                if (!manual && (!automatic || Arrays.equals(digest, previous))) return;
                runOnUiThread(() -> status.setText("Передача…"));
                send(this, address, type, raw);
                previous = digest;
                runOnUiThread(() -> status.setText("Скопировано на ПК"));
            } catch (IOException | RuntimeException error) {
                runOnUiThread(() -> status.setText("Не передано. Проверьте Bluetooth и разрешения. Максимум 65535 байт текста или 4 МиБ PNG."));
            } finally {
                runOnUiThread(() -> {
                    sending = false;
                    if (pending) { pending = false; transmit(false, false); }
                });
            }
        }, "PhoneLinkClip").start();
    }
}
