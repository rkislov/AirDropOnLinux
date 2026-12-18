package ru.altlinux.phonewake;

import android.app.*;
import android.bluetooth.*;
import android.content.*;
import android.os.*;
import android.widget.*;
import java.io.*;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.security.*;
import java.util.Arrays;
import java.util.concurrent.*;
import java.util.concurrent.atomic.AtomicBoolean;

/** Only read the clipboard while this screen is focused. No clipboard history. */
public final class TextSync extends Activity {
    static final int MAGIC = 0x504c4354;
    private static volatile byte[] previous;
    private ClipboardManager clipboard;
    private TextView status;
    private CheckBox live;
    private String address;
    private final AtomicBoolean sending = new AtomicBoolean();
    private final ClipboardManager.OnPrimaryClipChangedListener listener = () -> transmit(false);

    private static byte[] hash(byte[] bytes) {
        try { return MessageDigest.getInstance("SHA-256").digest(bytes); }
        catch (NoSuchAlgorithmException e) { throw new AssertionError(e); }
    }

    static boolean permitted(Context context, String peer) {
        return peer != null && peer.equals(Boot.selected(context))
                && peer.equals(Boot.settings(context).getString("clipboard", null));
    }

    static void receive(Context context, String peer, InputStream input, OutputStream output) throws IOException {
        DataInputStream in = new DataInputStream(input);
        byte[] raw = new byte[in.readUnsignedShort()];
        in.readFully(raw);
        String value = StandardCharsets.UTF_8.newDecoder().decode(ByteBuffer.wrap(raw)).toString();
        boolean ok = false;
        if (value.length() > 0 && value.indexOf(0) < 0 && permitted(context, peer)
                && !context.getSystemService(KeyguardManager.class).isDeviceLocked()) {
            previous = hash(raw);
            context.getSystemService(ClipboardManager.class).setPrimaryClip(ClipData.newPlainText("Phone Link", value));
            ok = true;
        }
        output.write(ok ? 'K' : 'N');
        output.flush();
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
        status.setText("Буфер обмена · " + address + "\nСкопируйте текст и вернитесь сюда. Не отправляйте пароли и коды.");
        panel.addView(status);
        Button share = new Button(this);
        share.setText("Отправить текст из буфера на ПК");
        share.setOnClickListener(v -> transmit(true));
        panel.addView(share);
        live = new CheckBox(this);
        live.setText("Синхронизировать новый текст при возврате на этот экран");
        live.setOnCheckedChangeListener((v, on) -> {
            if (on && hasWindowFocus()) previous = hash(read());
        });
        panel.addView(live);
        setContentView(panel);
    }

    private byte[] read() {
        ClipData data = clipboard.getPrimaryClip();
        if (data == null || data.getItemCount() == 0) return new byte[0];
        PersistableBundle extras = data.getDescription().getExtras();
        if (extras != null && extras.getBoolean("android.content.extra.IS_SENSITIVE", false)) return new byte[0];
        CharSequence value = data.getItemAt(0).getText();
        if (value == null || value.length() > 65535) return new byte[0];
        return value.toString().getBytes(StandardCharsets.UTF_8);
    }

    @Override public void onWindowFocusChanged(boolean focused) {
        super.onWindowFocusChanged(focused);
        clipboard.removePrimaryClipChangedListener(listener);
        if (focused) {
            clipboard.addPrimaryClipChangedListener(listener);
            transmit(false);
        }
    }

    @Override protected void onDestroy() {
        clipboard.removePrimaryClipChangedListener(listener);
        super.onDestroy();
    }

    private void transmit(boolean manual) {
        if (!hasWindowFocus() || (!manual && !live.isChecked()) || !permitted(this, address)) return;
        byte[] raw = read();
        if (raw.length == 0 || raw.length > 65535) {
            if (manual) status.setText("Нет доступного текста до 65535 байт");
            return;
        }
        if (!manual && Arrays.equals(hash(raw), previous)) return;
        if (!sending.compareAndSet(false, true)) return;
        status.setText("Передача…");
        new Thread(() -> {
            Handler timer = new Handler(Looper.getMainLooper());
            try {
                BluetoothDevice pc = getSystemService(BluetoothManager.class).getAdapter().getRemoteDevice(address);
                if (pc.getBondState() != BluetoothDevice.BOND_BONDED || !permitted(this, address))
                    throw new IOException();
                try (BluetoothSocket socket = pc.createRfcommSocketToServiceRecord(FileProtocol.DESKTOP)) {
                    timer.postDelayed(() -> { try { socket.close(); } catch (IOException ignored) {} }, 20000);
                    socket.connect();
                    if (!permitted(this, address)) throw new IOException();
                    DataOutputStream out = new DataOutputStream(socket.getOutputStream());
                    out.writeInt(MAGIC);
                    out.writeShort(raw.length);
                    out.write(raw);
                    out.flush();
                    if (socket.getInputStream().read() != 'K') throw new IOException();
                    previous = hash(raw);
                    runOnUiThread(() -> status.setText("Текст скопирован на ПК"));
                }
            } catch (IOException | RuntimeException error) {
                runOnUiThread(() -> status.setText("Проверьте Bluetooth и разрешение буфера на ПК"));
            } finally {
                timer.removeCallbacksAndMessages(null);
                sending.set(false);
            }
        }, "PhoneLinkText").start();
    }
}
