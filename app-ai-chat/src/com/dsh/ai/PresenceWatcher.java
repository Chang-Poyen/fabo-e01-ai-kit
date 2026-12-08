package com.dsh.ai;

import android.graphics.ImageFormat;
import android.graphics.Rect;
import android.graphics.YuvImage;
import android.hardware.Camera;
import android.os.Handler;
import android.os.Looper;
import android.view.SurfaceHolder;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * 有人来了就打招呼 —— 相机抽帧 + 上传判断。
 *
 * 相机 720p NV21，每 400ms 抓一帧压成 JPEG 发到视觉服务的 /vision/presence；
 * 服务端做迟滞/冷却，返回 greet=true 时回调 {@link Listener#onGreet(String)}。
 *
 * 只负责"取帧 + 上报"，不做任何识别；相机被占用时退避 5 秒重试。
 */
public class PresenceWatcher implements Camera.PreviewCallback {

    public interface Listener {
        void onGreet(String text);
    }

    public interface Logger {
        void log(String s);
    }

    private static final int TARGET_W = 1280;
    private static final int TARGET_H = 720;
    private static final int INTERVAL_MS = 400;
    private static final int JPEG_Q = 55;
    private static final long RETRY_MS = 5000;
    private static final String TAG = "PresenceWatcher";

    private final Listener listener;
    private final ExecutorService net = Executors.newSingleThreadExecutor();
    private final Handler h = new Handler(Looper.getMainLooper());

    private Camera cam;
    private SurfaceHolder holder;
    private byte[] buf;
    private int w, hgt;
    private volatile boolean running;
    private volatile String url = "";
    private long lastSent = 0;
    private long retryAt = 0;
    private Logger logger;

    public PresenceWatcher(Listener l) {
        this.listener = l;
    }

    public void setLogger(Logger l) {
        this.logger = l;
    }

    private void log(String s) {
        if (logger != null) logger.log(s);
        else android.util.Log.i(TAG, s);
    }

    public void setUrl(String u) {
        url = u == null ? "" : u;
    }

    public boolean isRunning() {
        return running && cam != null;
    }

    /** 幂等：surface 好了 / onResume / 后端地址变化都可以调。 */
    public void start(SurfaceHolder sh) {
        holder = sh;
        if (running) return;
        running = true;
        open();
    }

    public void stop() {
        running = false;
        release();
    }

    private void release() {
        if (cam != null) {
            try { cam.setPreviewCallbackWithBuffer(null); } catch (Throwable t) { }
            try { cam.stopPreview(); } catch (Throwable t) { }
            try { cam.release(); } catch (Throwable t) { }
            cam = null;
        }
    }

    private void open() {
        if (!running) return;
        if (System.currentTimeMillis() < retryAt) {
            h.postDelayed(new Runnable() { public void run() { open(); } }, RETRY_MS);
            return;
        }
        try {
            cam = Camera.open();
            Camera.Parameters p = cam.getParameters();
            Camera.Size size = pickSize(p.getSupportedPreviewSizes());
            if (size == null) throw new RuntimeException("no preview size");
            p.setPreviewSize(size.width, size.height);
            p.setPreviewFormat(ImageFormat.NV21);
            try { p.setPreviewFpsRange(5000, 30000); } catch (Throwable t) { }
            cam.setParameters(p);
            w = size.width;
            hgt = size.height;
            buf = new byte[w * hgt * 3 / 2];
            cam.addCallbackBuffer(buf);
            cam.setPreviewCallbackWithBuffer(this);
            cam.setPreviewDisplay(holder);
            cam.startPreview();
            log("PRESENCE camera " + w + "x" + hgt + " -> " + url);
        } catch (Throwable t) {
            log("PRESENCE camera open fail: " + t);
            release();
            retryAt = System.currentTimeMillis() + RETRY_MS;
            h.postDelayed(new Runnable() { public void run() { open(); } }, RETRY_MS);
        }
    }

    private Camera.Size pickSize(List<Camera.Size> sizes) {
        if (sizes != null) {
            for (Camera.Size s : sizes) {
                if (s.width == TARGET_W && s.height == TARGET_H) return s;
            }
            for (Camera.Size s : sizes) {
                if (s.width == 640 && s.height == 480) return s;
            }
        }
        Camera.Size best = sizes != null && sizes.size() > 0 ? sizes.get(0) : null;
        return best != null ? best : null;
    }

    @Override
    public void onPreviewFrame(byte[] data, Camera c) {
        if (data == null) return;
        if (!running) {
            try { c.addCallbackBuffer(data); } catch (Throwable t) { }
            return;
        }
        long now = System.currentTimeMillis();
        if (now - lastSent < INTERVAL_MS || url.length() == 0) {
            c.addCallbackBuffer(data);
            return;
        }
        lastSent = now;
        try {
            YuvImage yuv = new YuvImage(data, ImageFormat.NV21, w, hgt, null);
            ByteArrayOutputStream bos = new ByteArrayOutputStream(160000);
            yuv.compressToJpeg(new Rect(0, 0, w, hgt), JPEG_Q, bos);
            final byte[] jpg = bos.toByteArray();
            net.execute(new Runnable() {
                public void run() { post(jpg); }
            });
        } catch (Throwable t) {
            log("PRESENCE jpeg fail: " + t);
        }
        try { c.addCallbackBuffer(data); } catch (Throwable t) { }
    }

    private void post(byte[] jpg) {
        String u = url;
        if (u.length() == 0) return;
        HttpURLConnection conn = null;
        try {
            conn = (HttpURLConnection) new URL(u).openConnection();
            conn.setRequestMethod("POST");
            conn.setConnectTimeout(1500);
            conn.setReadTimeout(4000);
            conn.setDoOutput(true);
            conn.setRequestProperty("Content-Type", "image/jpeg");
            conn.setFixedLengthStreamingMode(jpg.length);
            OutputStream os = conn.getOutputStream();
            os.write(jpg);
            os.flush();
            os.close();
            int code = conn.getResponseCode();
            if (code != 200) {
                log("PRESENCE http " + code);
                return;
            }
            String r = readAll(conn.getInputStream());
            JSONObject o = new JSONObject(r);
            if (o.optBoolean("greet", false)) {
                String text = o.optString("text", "");
                log("PRESENCE greet px=" + o.optInt("px") + " took=" + o.optInt("took_ms")
                        + " text=" + text);
                if (listener != null) listener.onGreet(text);
            }
        } catch (Throwable t) {
            log("PRESENCE post fail: " + t);
        } finally {
            if (conn != null) conn.disconnect();
        }
    }

    private static String readAll(InputStream in) throws Exception {
        if (in == null) return "";
        ByteArrayOutputStream bos = new ByteArrayOutputStream();
        byte[] b = new byte[4096];
        int n;
        while ((n = in.read(b)) > 0) bos.write(b, 0, n);
        try { in.close(); } catch (Throwable t) { }
        return new String(bos.toByteArray(), "UTF-8");
    }
}
