package com.dsh.ai;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.os.Handler;
import android.os.Looper;
import android.view.View;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.File;
import java.io.FileInputStream;
import java.util.HashMap;
import java.util.Map;
import java.util.Random;

/**
 * 云端下发的形象包播放器（纯 Canvas，API 19 可用）。
 *
 * 包结构（由 avatar/bake/render.js 生成）：
 *   pack.json   { canvas:{w,h}, default:"neutral", faces:{ happy:{open,closed}, … } }
 *   faces/*.png 每个表情两张：睁眼 / 闭眼（闭眼帧用来做眨眼）
 *
 * 动作：呼吸（缩放 + 上下浮动）、随机眨眼、切表情时淡入。
 * 不加载 Live2D 的 moc3 —— moc3 只能由 Live2D 官方 Core 渲染，这台机器不引那个运行时。
 */
public class AvatarView extends View {

    private final Paint paint = new Paint(Paint.FILTER_BITMAP_FLAG);
    private final Handler handler = new Handler(Looper.getMainLooper());

    /**
     * 待回收的位图。以前在解码线程里直接 recycle()，而 onDraw 可能正拿着同一张图在画
     * → "Canvas: trying to use a recycled bitmap" 崩主线程（2026-12-02 实机日志）。
     * 现在只把引用挪进这个列表，回收动作丢回主线程空闲时执行，和 onDraw 天然串行。
     */
    private final java.util.List<Bitmap> deadBitmaps = new java.util.ArrayList<Bitmap>();

    private final Runnable recycleDead = new Runnable() {
        public void run() {
            java.util.List<Bitmap> tmp;
            synchronized (AvatarView.this) {
                if (deadBitmaps.isEmpty()) return;
                tmp = new java.util.ArrayList<Bitmap>(deadBitmaps);
                deadBitmaps.clear();
            }
            for (Bitmap b : tmp) {
                if (b != null && !b.isRecycled()) {
                    try { b.recycle(); } catch (Throwable ignored) { }
                }
            }
        }
    };

    private void recycleLater(Bitmap b) {
        if (b == null) return;
        synchronized (this) { deadBitmaps.add(b); }
        handler.post(recycleDead);
    }
    private final Random rnd = new Random();

    private File dir;
    private int imgW = 640, imgH = 800;
    private String defFace = "neutral";
    private final Map<String, String[]> faces = new HashMap<String, String[]>();

    /** 视觉小说构图：居中、底边贴屏幕底（台词框压住下半身）；不行就靠右 */
    private boolean centered = false;
    private float zoom = 1f;
    /** 竖直偏移：放大到超过屏幕时用它把头留在画面里（正数往下推） */
    private int offsetY = 0;

    /** 贴图里真正有像素的边界（画布四周有透明留白，按画布缩放会显得很小） */
    private int cbL = 0, cbT = 0, cbR = 0, cbB = 0;
    /** bounds 来自 pack.json（全帧并集），就别每换一次表情重算，否则画幅会跳 */
    private boolean boundsFromPack = false;

    /** 摸头动画：pack.json 里 pat.frames（模型自己的歪头帧），一次性解码常驻 */
    private String[] patFiles;
    private Bitmap[] patFrames;
    private int patFps = 10;
    private volatile boolean patting;
    private long patStart;

    private Bitmap open, closed;
    private String face = "neutral";
    private boolean blinking;
    private float t;
    private float fade = 1f;
    private long lastBlink;

    private final Runnable tick = new Runnable() {
        public void run() {
            t += 0.05f;
            long now = System.currentTimeMillis();
            // 眨眼：2~6 秒一次，闭 130ms
            if (!blinking && now - lastBlink > 2000 + rnd.nextInt(4000)) {
                blinking = true;
                lastBlink = now;
                invalidate();
                handler.postDelayed(new Runnable() {
                    public void run() {
                        blinking = false;
                        invalidate();
                    }
                }, 130);
            }
            if (fade < 1f) fade = Math.min(1f, fade + 0.08f);
            invalidate();
            handler.postDelayed(this, 40);
        }
    };

    public AvatarView(Context c) {
        super(c);
        paint.setAntiAlias(true);
        paint.setDither(true);
    }

    public void setCentered(boolean c) {
        centered = c;
        invalidate();
    }

    /** 1.0 大概是「立绘高度 = 屏幕高度」；1.2 会超出屏幕，需要配合 setOffsetY 取景 */
    public void setOffsetY(int px) {
        offsetY = px;
        invalidate();
    }

    /** 1.0 = 立绘高度铺满屏幕；0.95 = 头顶留一点白给状态字 */
    public void setZoom(float z) {
        zoom = z <= 0 ? 1f : z;
        invalidate();
    }

    public boolean hasPack() {
        return dir != null && open != null;
    }

    public String face() {
        return face;
    }

    /** 装载一个已解压的形象包目录。 */
    public void setPack(File packDir) {
        try {
            JSONObject p = new JSONObject(readAll(new File(packDir, "pack.json")));
            JSONObject canvas = p.optJSONObject("canvas");
            if (canvas != null) {
                imgW = canvas.optInt("w", 640);
                imgH = canvas.optInt("h", 800);
            }
            defFace = p.optString("default", "neutral");
            JSONObject fs = p.optJSONObject("faces");
            faces.clear();
            if (fs != null) {
                java.util.Iterator<String> it = fs.keys();
                while (it.hasNext()) {
                    String k = it.next();
                    JSONObject o = fs.optJSONObject(k);
                    if (o == null) continue;
                    faces.put(k, new String[]{o.optString("open"), o.optString("closed")});
                }
            }
            if (faces.isEmpty()) throw new RuntimeException("pack.json 里没有 faces");
            JSONArray bb = p.optJSONArray("bounds");
            if (bb != null && bb.length() == 4) {
                // 烘焙时算好的「所有帧的并集」：换表情/摸头时尺寸不会跳
                cbL = bb.optInt(0); cbT = bb.optInt(1);
                cbR = bb.optInt(2); cbB = bb.optInt(3);
                boundsFromPack = true;
            } else {
                boundsFromPack = false;
            }
            JSONObject pat = p.optJSONObject("pat");
            patFiles = null;
            if (pat != null) {
                JSONArray arr = pat.optJSONArray("frames");
                if (arr != null && arr.length() > 0) {
                    patFiles = new String[arr.length()];
                    for (int i = 0; i < arr.length(); i++) patFiles[i] = arr.optString(i, "");
                    patFps = Math.max(4, pat.optInt("fps", 10));
                }
            }
            dir = packDir;
            face = defFace;
            fade = 0f;
            loadBitmaps();
            if (patFiles != null) loadPatFrames(packDir, patFiles);
            handler.removeCallbacks(tick);
            handler.post(tick);
        } catch (Throwable e) {
            dir = null;
        }
        invalidate();
    }

    /** 后端下发的 8 种表情：neutral/happy/sad/angry/surprised/thinking/love/sleepy。 */
    public void setFace(String f) {
        if (f == null || f.length() == 0) f = defFace;
        if (f.equals(face)) return;
        face = f;
        fade = 0f;
        final String want = f;
        new Thread(new Runnable() {
            public void run() {
                loadBitmaps();
                if (!want.equals(face)) return;
                handler.post(new Runnable() {
                    public void run() {
                        invalidate();
                    }
                });
            }
        }, "avatar-face").start();
    }

    /** 摸头帧一次性解码好（6 帧 × 640×800 ≈ 12 MB），别在动画里现解。 */
    private void loadPatFrames(final File packDir, final String[] files) {
        new Thread(new Runnable() {
            public void run() {
                Bitmap[] arr = new Bitmap[files.length];
                for (int i = 0; i < files.length; i++) {
                    arr[i] = decode(new File(packDir, files[i]));
                }
                synchronized (AvatarView.this) {
                    Bitmap[] old = patFrames;
                    patFrames = arr;
                    if (old != null) for (Bitmap b : old) recycleLater(b);
                }
            }
        }, "avatar-pat").start();
    }

    /** 被摸头：放一遍 6 帧的小动画，放完回到当前表情。 */
    public void playPat() {
        synchronized (this) {
            if (patFrames == null || patFrames.length == 0 || dir == null) return;
        }
        patting = true;
        patStart = System.currentTimeMillis();
        invalidate();
        handler.postDelayed(patStop, patFrames.length * 1000L / patFps + 80);
    }

    private final Runnable patStop = new Runnable() {
        public void run() {
            patting = false;
            invalidate();
        }
    };

    private void loadBitmaps() {
        String[] names = faces.get(face);
        if (names == null) names = faces.get(defFace);
        if (names == null || dir == null) return;
        Bitmap o = decode(new File(dir, names[0]));
        Bitmap c = names.length > 1 && names[1] != null && names[1].length() > 0
                ? decode(new File(dir, names[1])) : o;
        if (o == null) return;
        synchronized (this) {
            Bitmap oldOpen = open, oldClosed = closed;
            open = o;
            closed = c;
            if (!boundsFromPack) computeBounds(o);
            if (oldOpen != null && oldOpen != open && oldOpen != closed) recycleLater(oldOpen);
            if (oldClosed != null && oldClosed != closed && oldClosed != open) recycleLater(oldClosed);
        }
    }

    /** 粗扫一遍 alpha，找贴图里真正的画面范围（80×80 采样，够准又便宜）。 */
    private void computeBounds(Bitmap b) {
        try {
            int w = b.getWidth(), h = b.getHeight();
            int step = Math.max(1, Math.min(w, h) / 80);
            int minX = w, minY = h, maxX = -1, maxY = -1;
            for (int y = 0; y < h; y += step) {
                for (int x = 0; x < w; x += step) {
                    if ((b.getPixel(x, y) >>> 24) > 24) {
                        if (x < minX) minX = x;
                        if (x > maxX) maxX = x;
                        if (y < minY) minY = y;
                        if (y > maxY) maxY = y;
                    }
                }
            }
            if (maxX > minX && maxY > minY) {
                cbL = minX; cbT = minY; cbR = maxX; cbB = maxY;
            } else {
                cbL = 0; cbT = 0; cbR = w; cbB = h;
            }
        } catch (Throwable t) {
            cbL = 0; cbT = 0; cbR = b.getWidth(); cbB = b.getHeight();
        }
    }

    private static Bitmap decode(File f) {
        try {
            if (!f.isFile()) return null;
            BitmapFactory.Options o = new BitmapFactory.Options();
            o.inPreferredConfig = Bitmap.Config.ARGB_8888;
            return BitmapFactory.decodeFile(f.getAbsolutePath(), o);
        } catch (Throwable t) {
            return null;
        }
    }

    private static String readAll(File f) throws Exception {
        FileInputStream in = new FileInputStream(f);
        java.io.ByteArrayOutputStream bo = new java.io.ByteArrayOutputStream();
        byte[] b = new byte[4096];
        int n;
        while ((n = in.read(b)) > 0) bo.write(b, 0, n);
        in.close();
        return new String(bo.toByteArray(), "UTF-8");
    }

    @Override
    protected void onDetachedFromWindow() {
        handler.removeCallbacks(tick);
        super.onDetachedFromWindow();
    }

    @Override
    protected void onDraw(Canvas c) {
        Bitmap bmp;
        synchronized (this) {
            bmp = (blinking && closed != null) ? closed : open;
            if (patting && patFrames != null) {
                int i = (int) ((System.currentTimeMillis() - patStart) * patFps / 1000);
                if (i >= 0 && i < patFrames.length && patFrames[i] != null) {
                    bmp = patFrames[i];          // 摸头动画优先
                } else {
                    patting = false;
                }
            }
        }
        if (bmp == null || bmp.isRecycled()) return;

        int w = getWidth(), h = getHeight();
        // 按「画面内容」而不是画布取景：画布四周的透明留白不算尺寸
        float cbW = Math.max(1, cbR - cbL), cbH = Math.max(1, cbB - cbT);
        float scale = (float) h * zoom / cbH;
        float breathe = 1f + 0.006f * (float) Math.sin(t);
        float dw = imgW * scale, dh = imgH * scale;
        float left = centered ? (w - cbW * scale) / 2f - cbL * scale
                              : w - dw - getPaddingRight();
        float top = h - cbB * scale + offsetY;
        // 放大到超过屏幕时，宁可让下半身（被台词框挡住的那截）出画面，
        // 也不能把头顶切掉
        float contentTop = top + cbT * scale;
        if (contentTop < 8f) top += (8f - contentTop);

        paint.setAlpha((int) (255 * fade));
        c.save();
        // 呼吸从「脚底中点」缩放：下半身稳住，头微微起伏
        float px = left + cbW * scale / 2f;
        float py = top + cbB * scale;
        c.translate(px, py);
        c.scale(breathe, breathe);
        c.translate(-px, -py);
        c.drawBitmap(bmp, null, new android.graphics.RectF(left, top, left + dw, top + dh), paint);
        c.restore();
        paint.setAlpha(255);
    }
}
