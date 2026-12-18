package ru.altlinux.phonewake;

import android.content.ContentResolver;
import android.database.Cursor;
import android.net.Uri;
import android.provider.DocumentsContract;
import android.provider.DocumentsContract.Document;
import java.io.IOException;
import java.util.*;

final class TreeFiles {
    private final ContentResolver resolver;
    private final Uri tree;
    private final Set<String> seen = new HashSet<>();
    private final List<Uri> uris;
    private final List<FileProtocol.Entry> files;

    TreeFiles(ContentResolver resolver, Uri tree, List<Uri> uris, List<FileProtocol.Entry> files) {
        this.resolver = resolver;
        this.tree = tree;
        this.uris = uris;
        this.files = files;
    }

    void collect() throws IOException {
        String id = DocumentsContract.getTreeDocumentId(tree);
        Uri root = DocumentsContract.buildDocumentUriUsingTree(tree, id);
        try (Cursor cursor = resolver.query(root, new String[]{Document.COLUMN_DISPLAY_NAME}, null, null, null)) {
            if (cursor == null || !cursor.moveToFirst()) throw new IOException("Папка недоступна");
            visit(id, FileProtocol.component(cursor.getString(0)), 1);
        }
        if (files.isEmpty()) throw new IOException("В папке нет файлов");
    }

    private void visit(String id, String path, int depth) throws IOException {
        if (depth >= 24 || !seen.add(id) || seen.size() > 2048) throw new IOException("Слишком много вложенных папок");
        Uri children = DocumentsContract.buildChildDocumentsUriUsingTree(tree, id);
        String[] columns = {Document.COLUMN_DOCUMENT_ID, Document.COLUMN_DISPLAY_NAME,
                Document.COLUMN_MIME_TYPE, Document.COLUMN_SIZE};
        try (Cursor cursor = resolver.query(children, columns, null, null, null)) {
            if (cursor == null) throw new IOException("Папка недоступна");
            while (cursor.moveToNext()) {
                String child = cursor.getString(0);
                String name = path + "/" + FileProtocol.component(cursor.getString(1));
                if (Document.MIME_TYPE_DIR.equals(cursor.getString(2))) visit(child, name, depth + 1);
                else {
                    if (files.size() >= FileProtocol.COUNT) throw new IOException("Больше 1024 файлов");
                    files.add(new FileProtocol.Entry(name, cursor.isNull(3) ? -1 : cursor.getLong(3)));
                    uris.add(DocumentsContract.buildDocumentUriUsingTree(tree, child));
                }
            }
        }
    }
}
