package com.dsh.ai;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.view.View;

import org.json.JSONObject;

import java.io.File;
import java.io.FileInputStream;

/**
 * 云端下发的背景（纯 Canvas，等比放大后居中裁切铺满）。
 *
 * 包结构：
 *   pack.json  {kind:"background", image:"bg.png", canvas:{w,h}}
 *   bg.png
 * 和形象包共用 AvatarSync 的下载 / 校验 / 解压 / 缓存。
 */
public class BackgroundView extends View {

    private final Paint paint = new Paint(Paint.FILTER_BITMAP_FLAG);
    private Bitmap bmp;
    private int imgW, imgH;

    public BackgroundView(Context c) {
        super(c);
        paint.setAntiAlias(true);
        paint.setDither(true);
    }

    public boolean hasPack() {
        return bmp != null;
    }

    public void setPack(File dir) {
        try {
            JSONObject p = new JSONObject(readAll(new File(dir, "pack.json")));
            String img = p.optString("image", "bg.png");
            File f = new File(dir, img);
            if (!f.isFile()) return;
            BitmapFactory.Options o = new BitmapFactory.Options();
            o.inPreferredConfig = Bitmap.Config.RGB_565;   // 背景不需要 alpha，省一半内存
            Bitmap b = BitmapFactory.decodeFile(f.getAbsolutePath(), o);
            if (b == null) return;
            if (bmp != null) bmp.recycle();
            bmp = b;
            imgW = b.getWidth();
            imgH = b.getHeight();
            invalidate();
        } catch (Throwable t) {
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
    protected void onDraw(Canvas c) {
        if (bmp == null) return;
        int w = getWidth(), h = getHeight();
        if (w == 0 || h == 0) return;
        float scale = Math.max((float) w / imgW, (float) h / imgH);
        float dw = imgW * scale, dh = imgH * scale;
        float left = (w - dw) / 2f, top = (h - dh) / 2f;
        android.graphics.Rect r = new android.graphics.Rect(
                (int) left, (int) top, (int) (left + dw), (int) (top + dh));
        c.drawBitmap(bmp, null, r, paint);
    }
}
