package ru.altlinux.phonewake;

import android.bluetooth.BluetoothSocket;
import android.content.*;
import android.database.Cursor;
import android.graphics.Bitmap;
import android.net.Uri;
import android.os.SystemClock;
import android.provider.DocumentsContract;
import android.provider.DocumentsContract.Document;
import android.util.Size;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.security.*;
import java.util.*;
import org.json.*;

/** Only provider-issued URIs from user-selected local trees. No path or URI supplied by the PC. */
final class Library {
    private static final String[] COLUMNS = {Document.COLUMN_DOCUMENT_ID, Document.COLUMN_DISPLAY_NAME,
            Document.COLUMN_MIME_TYPE, Document.COLUMN_SIZE, Document.COLUMN_LAST_MODIFIED};
    private static final String AUTHORITY = "com.android.externalstorage.documents";
    private static final int MAX = 10000;
    private static volatile BluetoothSocket active;
    private static volatile int generation;
    private static Map<String, Item> catalog = Collections.emptyMap();
    private static long refreshed;

    private static SharedPreferences settings(Context c) {
        return c.getSharedPreferences("library", Context.MODE_PRIVATE);
    }

    static Set<String> roots(Context c, String peer) {
        SharedPreferences prefs = settings(c);
        if (peer == null || !peer.equals(Boot.selected(c)) || !peer.equals(prefs.getString("peer", null)))
            return new TreeSet<>();
        return new TreeSet<>(prefs.getStringSet("trees", Collections.emptySet()));
    }

    static String label(Uri tree) {
        String id = DocumentsContract.getTreeDocumentId(tree);
        return id.substring(Math.max(id.lastIndexOf(':'), id.lastIndexOf('/')) + 1);
    }

    private static void invalidate() {
        generation++;
        catalog = Collections.emptyMap();
        BluetoothSocket socket = active;
        if (socket != null) try { socket.close(); } catch (IOException ignored) {}
    }

    static void add(Context c, String peer, Uri uri) throws IOException {
        if (peer == null || !peer.equals(Boot.selected(c)) || uri == null ||
                !AUTHORITY.equals(uri.getAuthority()) || !DocumentsContract.isTreeUri(uri))
            throw new IOException("Выберите локальную папку во внутренней памяти или на карте SD.");
        Set<String> trees = roots(c, peer);
        String id = DocumentsContract.getTreeDocumentId(uri);
        if (id.endsWith(":") || trees.size() >= 8) throw new IOException("Выберите до восьми отдельных папок.");
        FileProtocol.component(label(uri));
        for (String saved : trees) {
            Uri other = Uri.parse(saved);
            String old = DocumentsContract.getTreeDocumentId(other);
            if (label(other).equalsIgnoreCase(label(uri)) || (id + "/").startsWith(old + "/") ||
                    (old + "/").startsWith(id + "/"))
                throw new IOException("Папка уже выбрана, вложена в другую или совпадает по имени.");
        }
        c.getContentResolver().takePersistableUriPermission(uri, Intent.FLAG_GRANT_READ_URI_PERMISSION);
        trees.add(uri.toString());
        settings(c).edit().putString("peer", peer).putStringSet("trees", trees).apply();
        invalidate();
    }

    static void remove(Context c, String tree) {
        Set<String> trees = new HashSet<>(settings(c).getStringSet("trees", Collections.emptySet()));
        for (String old : new ArrayList<>(trees)) {
            if (tree != null && !tree.equals(old)) continue;
            trees.remove(old);
            try {
                c.getContentResolver().releasePersistableUriPermission(Uri.parse(old),
                        Intent.FLAG_GRANT_READ_URI_PERMISSION);
            } catch (SecurityException ignored) {}
        }
        settings(c).edit().putStringSet("trees", trees).apply();
        invalidate();
    }

    private static final class Item {
        final Uri uri;
        final String path, key;
        final long size, modified;
        final boolean photo;
        Item(Uri uri, String path, long size, long modified, boolean photo) throws IOException {
            this.uri = uri;
            this.path = path;
            this.size = size;
            this.modified = modified;
            this.photo = photo;
            new FileProtocol.Entry(path, size);
            try {
                byte[] digest = MessageDigest.getInstance("SHA-256").digest(
                        (uri.toString() + "\0" + size + "\0" + modified).getBytes(StandardCharsets.UTF_8));
                StringBuilder hex = new StringBuilder();
                for (byte b : digest) hex.append(Integer.toHexString(256 + (b & 255)).substring(1));
                key = hex.toString();
            } catch (NoSuchAlgorithmException e) { throw new IOException(e); }
        }
    }

    private static final class Scan {
        final Map<String, Item> items = new HashMap<>();
        final Set<String> seen = new HashSet<>();
        final JSONArray list = new JSONArray();
        final ContentResolver resolver;
        final int revision;
        int skipped, bytes;

        Scan(Context c, int revision) { resolver = c.getContentResolver(); this.revision = revision; }

        void walk(Uri tree, String parent, String path, int depth) throws IOException {
            if (!seen.add(parent) || depth >= 24) { skipped++; return; }
            Uri children = DocumentsContract.buildChildDocumentsUriUsingTree(tree, parent);
            try (Cursor cursor = resolver.query(children, COLUMNS, null, null, null)) {
                if (cursor == null) throw new IOException("Каталог недоступен");
                while (cursor.moveToNext()) {
                    if (revision != generation) throw new IOException("Доступ отозван");
                    if (items.size() + seen.size() > MAX || bytes > 3800000)
                        throw new IOException("Слишком много файлов");
                    String id = cursor.getString(0);
                    String name = cursor.getString(1);
                    String type = cursor.getString(2);
                    if (id == null || name == null || type == null || name.startsWith(".")) continue;
                    try { FileProtocol.component(name); } catch (IOException bad) { skipped++; continue; }
                    String full = path + "/" + name;
                    if (Document.MIME_TYPE_DIR.equals(type)) {
                        walk(tree, id, full, depth + 1);
                        continue;
                    }
                    if (cursor.isNull(3) || cursor.getLong(3) < 0) { skipped++; continue; }
                    Uri uri = DocumentsContract.buildDocumentUriUsingTree(tree, id);
                    Item item;
                    try {
                        item = new Item(uri, full, cursor.getLong(3), Math.max(0, cursor.getLong(4)),
                                type.startsWith("image/"));
                    } catch (IOException unsupported) { skipped++; continue; }
                    items.put(item.key, item);
                    JSONArray row = new JSONArray().put(item.key).put(full).put(item.size).put(item.modified).put(item.photo);
                    bytes += row.toString().getBytes(StandardCharsets.UTF_8).length + 1;
                    list.put(row);
                }
            }
        }
    }

    private static byte[] preview(ContentResolver resolver, Item item) {
        if (!item.photo) return new byte[0];
        try {
            Bitmap thumb = resolver.loadThumbnail(item.uri, new Size(240, 240), null);
            try (ByteArrayOutputStream buf = new ByteArrayOutputStream()) {
                if (thumb.compress(Bitmap.CompressFormat.JPEG, 78, buf) && buf.size() <= 131072)
                    return buf.toByteArray();
            } finally { thumb.recycle(); }
        } catch (IOException | RuntimeException unsupported) { /* Original is still available. */ }
        return new byte[0];
    }

    static void serve(Context c, String peer, String command, InputStream input, BluetoothSocket socket,
                      Runnable heartbeat) throws IOException {
        active = socket;
        try {
            int revision = generation;
            Set<String> trees = roots(c, peer);
            DataOutputStream out = new DataOutputStream(socket.getOutputStream());
            if (trees.isEmpty()) { out.writeByte('N'); return; }
            if ("SVL1".equals(command)) {
                Scan scan = new Scan(c, revision);
                try {
                    for (String tree : trees) {
                        Uri root = Uri.parse(tree);
                        scan.walk(root, DocumentsContract.getTreeDocumentId(root), label(root), 0);
                        heartbeat.run();
                    }
                } catch (IOException | RuntimeException e) { out.writeByte('E'); return; }
                byte[] data = scan.list.toString().getBytes(StandardCharsets.UTF_8);
                if (revision != generation || data.length > 4000000) { out.writeByte('E'); return; }
                catalog = scan.items;
                refreshed = SystemClock.elapsedRealtime();
                out.writeByte('K');
                out.writeInt(scan.skipped);
                out.writeInt(data.length);
                out.write(data);
                return;
            }
            boolean thumb = "SVT1".equals(command);
            DataInputStream in = new DataInputStream(input);
            int count = in.readUnsignedByte();
            if (count < 1 || count > (thumb ? 24 : 1)) return;
            List<Item> requested = new ArrayList<>();
            for (int i = 0; i < count; ++i) {
                byte[] id = new byte[64];
                in.readFully(id);
                Item item = catalog.get(new String(id, StandardCharsets.US_ASCII));
                if (item == null || revision != generation || SystemClock.elapsedRealtime() - refreshed > 600000) {
                    out.writeByte('R');
                    return;
                }
                requested.add(item);
            }
            if (thumb) {
                out.writeByte('K');
                for (Item item : requested) {
                    byte[] data = preview(c.getContentResolver(), item);
                    if (revision != generation) return;
                    out.writeInt(data.length);
                    out.write(data);
                    heartbeat.run();
                }
                return;
            }
            Item item = requested.get(0);
            try (Cursor check = c.getContentResolver().query(item.uri, COLUMNS, null, null, null)) {
                if (check == null || !check.moveToFirst() || check.getLong(3) != item.size ||
                        Math.max(0, check.getLong(4)) != item.modified) { out.writeByte('R'); return; }
            }
            java.net.InetAddress address = FileSpeed.address(c);
            if ("SVA1".equals(command) && address == null) { out.writeByte('W'); return; }
            if (revision != generation) return;
            out.writeByte('K');
            FileProtocol.send(input, out, Collections.singletonList(new FileProtocol.Entry(item.path, item.size)),
                    i -> c.getContentResolver().openInputStream(item.uri),
                    (entry, n, transport) -> heartbeat.run(), address, null);
        } finally { active = null; }
    }
}
