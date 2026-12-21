package com.jarvis.phone;

import android.content.ContentProvider;
import android.content.ContentValues;
import android.content.Context;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.provider.OpenableColumns;
import java.io.File;
import java.io.FileNotFoundException;

/** Where the camera app puts a photo you take for Jarvis: a file in the app's own cache, deleted after an hour. */
public class Shots extends ContentProvider {
    private File file(Uri u) {
        String name = u.getLastPathSegment();
        if (name == null || !name.matches("photo-\\d+\\.jpg")) throw new SecurityException("not a photo of ours");
        File dir = new File(getContext().getCacheDir(), "shots");
        dir.mkdirs();
        File[] old = dir.listFiles();
        if (old != null) for (File f : old) if (f.lastModified() < System.currentTimeMillis() - 3_600_000) f.delete();
        return new File(dir, name);
    }

    static boolean has(Context c, Uri u) {
        return u != null && new File(new File(c.getCacheDir(), "shots"), String.valueOf(u.getLastPathSegment())).length() > 0;
    }

    @Override public ParcelFileDescriptor openFile(Uri u, String mode) throws FileNotFoundException {
        int m = mode.contains("w") ? ParcelFileDescriptor.MODE_READ_WRITE | ParcelFileDescriptor.MODE_CREATE | ParcelFileDescriptor.MODE_TRUNCATE : ParcelFileDescriptor.MODE_READ_ONLY;
        return ParcelFileDescriptor.open(file(u), m);
    }

    @Override public Cursor query(Uri u, String[] cols, String sel, String[] args, String order) {
        File f = file(u);
        MatrixCursor c = new MatrixCursor(new String[]{OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE});
        c.addRow(new Object[]{f.getName(), f.length()});
        return c;
    }

    @Override public String getType(Uri u) { return "image/jpeg"; }
    @Override public boolean onCreate() { return true; }
    @Override public Uri insert(Uri u, ContentValues v) { return null; }
    @Override public int delete(Uri u, String s, String[] a) { return 0; }
    @Override public int update(Uri u, ContentValues v, String s, String[] a) { return 0; }
}
