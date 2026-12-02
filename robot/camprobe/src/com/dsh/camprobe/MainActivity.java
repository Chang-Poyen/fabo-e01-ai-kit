package com.dsh.camprobe;

import android.app.Activity;
import android.graphics.ImageFormat;
import android.hardware.Camera;
import android.media.MediaRecorder;
import android.os.Bundle;
import android.os.Environment;
import android.os.Handler;
import android.util.Log;
import android.view.SurfaceHolder;
import android.view.SurfaceView;
import android.view.ViewGroup;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import java.io.File;
import java.io.FileOutputStream;
import java.io.OutputStreamWriter;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.List;
import java.util.Locale;

/**
 * Camera1 probe for Fabo E01 (Android 4.4, sun9i, V4L2 HAL).
 *
 * Measures, without root:
 *   - number of cameras exposed by the Android HAL
 *   - supported preview / picture sizes
 *   - real preview frame rate at several sizes (onPreviewFrame callback count)
 *   - still-capture latency and JPEG size at the largest picture size
 *
 * Results are shown on screen and written to /sdcard/camprobe_report.txt.
 */
public class MainActivity extends Activity implements SurfaceHolder.Callback {

    private static final String TAG = "CamProbe";
    private static final int MEASURE_MS = 5000;
    private static final int WARMUP_MS = 1000;

    private static final int[][] SIZES = {
            {640, 480}, {1280, 720}, {1920, 1080}, {320, 240}
    };

    private TextView out;
    private SurfaceView surface;
    private final StringBuilder sb = new StringBuilder();
    private final Handler h = new Handler();

    private Camera cam;
    private int frames;
    private long t0;
    private int sizeIdx;
    private boolean running;
    private byte[] previewBuf;

    private int maxPicW, maxPicH;
    private String report = "";

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.HORIZONTAL);

        ScrollView sv = new ScrollView(this);
        out = new TextView(this);
        out.setTextSize(12);
        out.setPadding(12, 8, 12, 8);
        sv.addView(out);

        surface = new SurfaceView(this);
        surface.getHolder().addCallback(this);
        surface.getHolder().setFixedSize(640, 480);

        root.addView(sv, new LinearLayout.LayoutParams(720, ViewGroup.LayoutParams.MATCH_PARENT));
        root.addView(surface, new LinearLayout.LayoutParams(400, 300));
        setContentView(root);

        line("CamProbe  " + new SimpleDateFormat("yyyy-MM-dd HH:mm:ss", Locale.US).format(new Date()));
        line("Android " + android.os.Build.VERSION.RELEASE + " / " + android.os.Build.MODEL);
        line("");
    }

    private void line(String s) {
        Log.i(TAG, s);
        sb.append(s).append('\n');
        out.setText(sb.toString());
    }

    @Override
    public void surfaceCreated(SurfaceHolder holder) {
        if (running) return;
        running = true;
        h.postDelayed(new Runnable() {
            public void run() {
                probeAll();
            }
        }, 500);
    }

    @Override public void surfaceChanged(SurfaceHolder holder, int f, int w, int hh) {}
    @Override public void surfaceDestroyed(SurfaceHolder holder) { releaseCam(); }

    private void releaseCam() {
        if (cam != null) {
            try { cam.setPreviewCallback(null); } catch (Exception ignored) {}
            try { cam.stopPreview(); } catch (Exception ignored) {}
            try { cam.release(); } catch (Exception ignored) {}
            cam = null;
        }
    }

    private void probeAll() {
        int n = -1;
        try {
            n = Camera.getNumberOfCameras();
        } catch (Throwable t) {
            line("getNumberOfCameras failed: " + t);
        }
        line("getNumberOfCameras() = " + n);

        for (int id = 0; id < Math.max(n, 1) + 1; id++) {
            Camera c = null;
            try {
                c = Camera.open(id);
                Camera.CameraInfo ci = new Camera.CameraInfo();
                Camera.getCameraInfo(id, ci);
                line("camera " + id + ": facing=" + ci.facing
                        + " orientation=" + ci.orientation + "  <-- OPEN OK");
                c.release();
            } catch (Throwable t) {
                line("camera " + id + ": open failed (" + t.getClass().getSimpleName() + ": " + t.getMessage() + ")");
            } finally {
                if (c != null) {
                    try { c.release(); } catch (Exception ignored) {}
                }
            }
        }
        line("");
        sizeIdx = 0;
        measureNext();
    }

    private void measureNext() {
        releaseCam();
        if (sizeIdx >= SIZES.length) {
            stillCapture();
            return;
        }
        final int pw = SIZES[sizeIdx][0], ph = SIZES[sizeIdx][1];
        sizeIdx++;

        try {
            cam = Camera.open(0);
            Camera.Parameters p = cam.getParameters();

            if (sizeIdx == 1) {
                line("--- supported sizes (camera 0) ---");
                List<Camera.Size> pv = p.getSupportedPreviewSizes();
                StringBuilder a = new StringBuilder("preview:");
                for (Camera.Size s : pv) a.append(' ').append(s.width).append('x').append(s.height);
                line(a.toString());
                List<Camera.Size> pics = p.getSupportedPictureSizes();
                StringBuilder b = new StringBuilder("picture:");
                for (Camera.Size s : pics) b.append(' ').append(s.width).append('x').append(s.height);
                line(b.toString());
                StringBuilder fm = new StringBuilder("preview formats:");
                try {
                    for (Integer f : p.getSupportedPreviewFormats()) fm.append(' ').append(f);
                } catch (Throwable t) {
                    fm.append(" n/a");
                }
                line(fm.toString());
                StringBuilder fo = new StringBuilder("focus modes:");
                try {
                    for (String f : p.getSupportedFocusModes()) fo.append(' ').append(f);
                } catch (Throwable t) {
                    fo.append(" n/a");
                }
                line(fo.toString());
                for (Camera.Size s : pics) {
                    if (s.width * s.height > maxPicW * maxPicH) { maxPicW = s.width; maxPicH = s.height; }
                }
                line("max picture = " + maxPicW + "x" + maxPicH);
                line("flash=" + p.getFlashMode() + " focus=" + p.getFocusMode()
                        + " wb=" + p.getWhiteBalance() + " fps-range=" + safeFps(p));
                line("--- preview fps ---");
            }

            p.setPreviewSize(pw, ph);
            try {
                List<Integer> fmts = p.getSupportedPreviewFormats();
                if (fmts != null && fmts.contains(ImageFormat.NV21)) {
                    p.setPreviewFormat(ImageFormat.NV21);
                }
            } catch (Throwable ignored) {}
            cam.setParameters(p);

            previewBuf = new byte[pw * ph * 3 / 2];
            cam.addCallbackBuffer(previewBuf);
            frames = 0;
            cam.setPreviewCallbackWithBuffer(new Camera.PreviewCallback() {
                public void onPreviewFrame(byte[] data, Camera c) {
                    frames++;
                    if (data != null) c.addCallbackBuffer(data);
                }
            });
            cam.setPreviewDisplay(surface.getHolder());
            cam.startPreview();
            t0 = System.currentTimeMillis();

            h.postDelayed(new Runnable() {
                public void run() {
                    int n = frames;
                    long dt = System.currentTimeMillis() - t0;
                    double fps = n * 1000.0 / Math.max(dt, 1);
                    line(String.format(Locale.US, "%4dx%-4d  frames=%3d in %4d ms  => %.1f fps",
                            pw, ph, n, dt, fps));
                    measureNext();
                }
            }, WARMUP_MS + MEASURE_MS);

        } catch (Throwable t) {
            line(pw + "x" + ph + "  FAILED: " + t);
            h.postDelayed(new Runnable() {
                public void run() { measureNext(); }
            }, 200);
        }
    }

    private String safeFps(Camera.Parameters p) {
        try {
            List<int[]> r = p.getSupportedPreviewFpsRange();
            StringBuilder s = new StringBuilder();
            for (int[] x : r) s.append(x[0]).append('-').append(x[1]).append(' ');
            return s.toString();
        } catch (Throwable t) {
            return "n/a";
        }
    }

    private void stillCapture() {
        releaseCam();
        line("");
        line("--- still capture at " + maxPicW + "x" + maxPicH + " ---");
        try {
            cam = Camera.open(0);
            Camera.Parameters p = cam.getParameters();
            p.setPreviewSize(640, 480);
            p.setPictureSize(maxPicW, maxPicH);
            p.setPictureFormat(ImageFormat.JPEG);
            p.setJpegQuality(95);
            cam.setParameters(p);
            cam.setPreviewDisplay(surface.getHolder());
            cam.startPreview();
            final long ts = System.currentTimeMillis();
            cam.takePicture(null, null, new Camera.PictureCallback() {
                public void onPictureTaken(byte[] data, Camera c) {
                    long dt = System.currentTimeMillis() - ts;
                    String name = "/sdcard/camprobe_" + maxPicW + "x" + maxPicH + ".jpg";
                    try {
                        FileOutputStream fos = new FileOutputStream(name);
                        fos.write(data);
                        fos.close();
                        line(String.format(Locale.US,
                                "JPEG %d bytes (%.0f KB) in %d ms -> %s",
                                data.length, data.length / 1024.0, dt, name));
                    } catch (Throwable t) {
                        line("save failed: " + t);
                    }
                    line("");
                    writeReport();
                    releaseCam();
                    recordVideo();
                }
            });
        } catch (Throwable t) {
            line("still capture FAILED: " + t);
            writeReport();
            releaseCam();
        }
    }

    private void recordVideo() {
        line("--- video recording 640x480 @25fps, 5 s ---");
        MediaRecorder mr = null;
        try {
            cam = Camera.open(0);
            Camera.Parameters p = cam.getParameters();
            p.setPreviewSize(640, 480);
            cam.setParameters(p);
            cam.setPreviewDisplay(surface.getHolder());
            cam.startPreview();
            cam.unlock();

            final File f = new File("/sdcard/camprobe.mp4");
            if (f.exists()) f.delete();
            mr = new MediaRecorder();
            mr.setCamera(cam);
            mr.setVideoSource(MediaRecorder.VideoSource.CAMERA);
            mr.setOutputFormat(MediaRecorder.OutputFormat.MPEG_4);
            mr.setVideoEncoder(MediaRecorder.VideoEncoder.H264);
            mr.setVideoSize(640, 480);
            mr.setVideoFrameRate(25);
            mr.setVideoEncodingBitRate(2000000);
            mr.setOutputFile(f.getAbsolutePath());
            long t = System.currentTimeMillis();
            mr.prepare();
            final long prep = System.currentTimeMillis() - t;
            final MediaRecorder rec = mr;
            mr.start();
            h.postDelayed(new Runnable() {
                public void run() {
                    long t1 = System.currentTimeMillis();
                    try { rec.stop(); } catch (Throwable t) { line("stop failed: " + t); }
                    long dt = System.currentTimeMillis() - t1;
                    try { rec.release(); } catch (Throwable ignored) {}
                    try { cam.lock(); } catch (Throwable ignored) {}
                    releaseCam();
                    line(String.format(Locale.US, "recorded %.1f s (prepare %d ms, stop %d ms), file=%d bytes",
                            5.0, prep, dt, f.length()));
                    line("");
                    line("DONE. report -> /sdcard/camprobe_report.txt");
                    writeReport();
                }
            }, 5000);
        } catch (Throwable t) {
            line("video recording FAILED: " + t);
            if (mr != null) { try { mr.release(); } catch (Throwable ignored) {} }
            releaseCam();
            writeReport();
        }
    }

    private void writeReport() {
        report = sb.toString();
        try {
            File f = new File("/sdcard/camprobe_report.txt");
            FileOutputStream fos = new FileOutputStream(f, false);
            OutputStreamWriter w = new OutputStreamWriter(fos, "UTF-8");
            w.write(report);
            w.close();
        } catch (Throwable t) {
            Log.w(TAG, "write report failed", t);
        }
    }
}
