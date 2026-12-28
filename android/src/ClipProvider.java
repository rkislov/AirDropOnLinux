package ru.altlinux.phonewake;

import android.content.*;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
import android.os.*;
import android.provider.OpenableColumns;
import java.io.*;
import java.util.UUID;

/** One transient image. Android grants the clipboard reader access to this URI only. */
public final class ClipProvider extends ContentProvider {
    static final String AUTHORITY = "ru.altlinux.phonewake.clip";
    private static final Handler timer = new Handler(Looper.getMainLooper());
    private static Uri current;
    private static byte[] image;
    private static String owner;
    private static long expires;

    static synchronized void clear() {
        timer.removeCallbacksAndMessages(null);
        image = null;
        current = null;
        owner = null;
    }

    static synchronized ClipData publish(String peer, byte[] png) {
        clear();
        current = Uri.parse("content://" + AUTHORITY + "/" + UUID.randomUUID() + ".png");
        image = png;
        owner = peer;
        expires = SystemClock.elapsedRealtime() + 3600000;
        timer.postDelayed(ClipProvider::clear, 3600000);
        return new ClipData("Связка", new String[]{"image/png"}, new ClipData.Item(current));
    }

    @Override public boolean onCreate() { return true; }
    private byte[] lookup(Uri uri) {
        Context c = getContext();
        synchronized (ClipProvider.class) {
            return uri.equals(current) && SystemClock.elapsedRealtime() < expires
                    && TextSync.allowed(c, owner, TextSync.IMAGE) ? image : null;
        }
    }

    @Override public String getType(Uri uri) { return "image/png"; }
    @Override public Cursor query(Uri uri, String[] projection, String sel, String[] args, String order) {
        String name = OpenableColumns.DISPLAY_NAME, size = OpenableColumns.SIZE;
        MatrixCursor cursor = new MatrixCursor(projection == null ? new String[]{name, size} : projection);
        byte[] data = lookup(uri);
        if (data != null) {
            MatrixCursor.RowBuilder row = cursor.newRow();
            for (String column : cursor.getColumnNames())
                row.add(name.equals(column) ? "Svyazka.png" : size.equals(column) ? data.length : null);
        }
        return cursor;
    }

    @Override public ParcelFileDescriptor openFile(Uri uri, String mode) throws FileNotFoundException {
        byte[] data = lookup(uri);
        if (!"r".equals(mode) || data == null) throw new FileNotFoundException();
        return openPipeHelper(uri, "image/png", null, data, (pipe, u, type, options, bytes) -> {
            try (OutputStream out = new ParcelFileDescriptor.AutoCloseOutputStream(pipe)) {
                out.write(bytes);
            } catch (IOException ignored) {}
        });
    }

    public int delete(Uri u, String s, String[] args) { throw new UnsupportedOperationException(); }
    public int update(Uri u, ContentValues v, String s, String[] args) { throw new UnsupportedOperationException(); }
    public Uri insert(Uri u, ContentValues v) { throw new UnsupportedOperationException(); }
}
