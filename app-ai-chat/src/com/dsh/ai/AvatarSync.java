package com.dsh.ai;

import android.content.Context;

import java.io.BufferedInputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.security.MessageDigest;
import java.util.zip.ZipEntry;
import java.util.zip.ZipInputStream;

/**
 * 云端形象包：下载 → 校验 sha256 → 解压 → 缓存。
 *
 * 后端在每轮 /agent/chat 的 ui.avatar 里下发：
 *   {"id":"deepseek_chan","ver":"1.0.0","url":"http://192.168.22.88:8010/avatars/...zip",
 *    "sha256":"…","size":5786639}
 * App 发现本地没有这个 id@ver，就拉下来解到
 *   /sdcard/Android/data/com.dsh.ai/files/avatar/<id>/<ver>/
 * 解压成功写一个 .ok 标记，下次直接复用（换版本才重新下载）。
 */
public class AvatarSync {

    public interface Callback {
        void onProgress(int pct, String msg);

        void onReady(File dir);

        void onFail(String err);
    }

    private static File base(Context c) {
        File d = c.getExternalFilesDir(null);
        if (d == null) d = c.getFilesDir();
        return new File(d, "avatar");
    }

    public static File dirFor(Context c, String id, String ver) {
        return new File(new File(base(c), id), ver);
    }

    public static boolean ready(Context c, String id, String ver) {
        return new File(dirFor(c, id, ver), ".ok").isFile();
    }

    /** 磁盘上任何一套已解压好的包（开机恢复用）：kind = avatar / background。 */
    public static File anyCached(Context c, String kind) {
        File root = base(c);
        File[] ids = root.listFiles();
        if (ids == null) return null;
        for (File id : ids) {
            File[] vers = id.listFiles();
            if (vers == null) continue;
            for (File ver : vers) {
                if (!ver.isDirectory() || !new File(ver, ".ok").isFile()) continue;
                if (kind.equals(kindOf(ver))) return ver;
            }
        }
        return null;
    }

    /** pack.json 里的 kind，没写就当形象包。 */
    public static String kindOf(File dir) {
        try {
            String json = readText(new File(dir, "pack.json"));
            int i = json.indexOf("\"kind\"");
            if (i < 0) return "avatar";
            int a = json.indexOf('"', i + 6);
            int b = json.indexOf('"', a + 1);
            return json.substring(a + 1, b);
        } catch (Throwable t) {
            return "avatar";
        }
    }

    private static String readText(File f) throws Exception {
        java.io.FileInputStream in = new java.io.FileInputStream(f);
        java.io.ByteArrayOutputStream bo = new java.io.ByteArrayOutputStream();
        byte[] b = new byte[4096];
        int n;
        while ((n = in.read(b)) > 0) bo.write(b, 0, n);
        in.close();
        return new String(bo.toByteArray(), "UTF-8");
    }

    /** 在后台线程确保形象包就位；已就位直接回调 onReady。 */
    public static void ensure(final Context c, final String id, final String ver,
                              final String url, final String sha256, final long size,
                              final Callback cb) {
        final File dir = dirFor(c, id, ver);
        if (ready(c, id, ver)) {
            cb.onReady(dir);
            return;
        }
        new Thread(new Runnable() {
            public void run() {
                File part = new File(dir.getParentFile(), ver + ".part");
                try {
                    File parent = part.getParentFile();
                    if (parent != null && !parent.exists()) parent.mkdirs();
                    cb.onProgress(0, "正在下载形象…");
                    download(url, part, size, cb);

                    String got = sha256Of(part);
                    if (sha256 != null && sha256.length() > 0 && !sha256.equalsIgnoreCase(got)) {
                        part.delete();
                        throw new RuntimeException("sha256 不匹配 " + got);
                    }

                    cb.onProgress(97, "正在解压…");
                    File tmp = new File(dir.getParentFile(), ver + ".tmp");
                    deleteTree(tmp);
                    unzip(part, tmp);
                    deleteTree(dir);
                    if (!tmp.renameTo(dir)) throw new RuntimeException("解压目录改名失败");
                    part.delete();

                    FileOutputStream ok = new FileOutputStream(new File(dir, ".ok"));
                    ok.write((got + "\n").getBytes("UTF-8"));
                    ok.close();
                    cb.onProgress(100, "形象已就绪");
                    cb.onReady(dir);
                } catch (Throwable t) {
                    part.delete();
                    cb.onFail(String.valueOf(t.getMessage()));
                }
            }
        }, "avatar-sync").start();
    }

    private static void download(String url, File out, long expect, Callback cb) throws Exception {
        HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
        c.setConnectTimeout(8000);
        c.setReadTimeout(30000);
        c.setRequestProperty("Connection", "close");
        int code = c.getResponseCode();
        if (code < 200 || code >= 300) throw new RuntimeException("HTTP " + code);
        long total = c.getContentLength();
        if (total <= 0) total = expect;

        InputStream in = new BufferedInputStream(c.getInputStream(), 16384);
        OutputStream os = new FileOutputStream(out);
        byte[] buf = new byte[16384];
        long done = 0;
        int n;
        while ((n = in.read(buf)) > 0) {
            os.write(buf, 0, n);
            done += n;
            if (total > 0) cb.onProgress((int) (done * 95 / total), "正在下载形象…");
        }
        os.close();
        in.close();
        c.disconnect();
        if (total > 0 && done != total) throw new RuntimeException("下载不完整 " + done + "/" + total);
    }

    private static void unzip(File zip, File dst) throws Exception {
        ZipInputStream zis = new ZipInputStream(new FileInputStream(zip));
        byte[] buf = new byte[16384];
        ZipEntry e;
        String root = dst.getCanonicalPath();
        while ((e = zis.getNextEntry()) != null) {
            File f = new File(dst, e.getName());
            // 防 zip slip：解出来的路径必须在目标目录里
            if (!f.getCanonicalPath().startsWith(root)) throw new RuntimeException("非法路径 " + e.getName());
            if (e.isDirectory()) {
                f.mkdirs();
            } else {
                File p = f.getParentFile();
                if (p != null && !p.exists()) p.mkdirs();
                FileOutputStream os = new FileOutputStream(f);
                int n;
                while ((n = zis.read(buf)) > 0) os.write(buf, 0, n);
                os.close();
            }
            zis.closeEntry();
        }
        zis.close();
    }

    private static String sha256Of(File f) throws Exception {
        MessageDigest md = MessageDigest.getInstance("SHA-256");
        InputStream in = new FileInputStream(f);
        byte[] buf = new byte[16384];
        int n;
        while ((n = in.read(buf)) > 0) md.update(buf, 0, n);
        in.close();
        StringBuilder sb = new StringBuilder();
        for (byte b : md.digest()) sb.append(String.format("%02x", b));
        return sb.toString();
    }

    private static void deleteTree(File f) {
        if (f == null || !f.exists()) return;
        File[] kids = f.listFiles();
        if (kids != null) for (File k : kids) deleteTree(k);
        f.delete();
    }
}
