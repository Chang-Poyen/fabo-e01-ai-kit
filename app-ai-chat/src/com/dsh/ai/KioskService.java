package com.dsh.ai;

import android.app.Notification;
import android.app.PendingIntent;
import android.app.Service;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.IntentFilter;
import android.content.Intent;
import android.media.MediaPlayer;
import android.os.Handler;
import android.os.IBinder;

import java.io.File;
import java.io.FileWriter;

public class KioskService extends Service {
    private static final int MASK_DOWN = 0; // MASK_STATE_CLOSE
    private static final int MASK_OPEN = 2; // MASK_STATE_OPEN
    /** 踢原厂脸的冷却，避免和它对打 */
    private static final long KICK_MS = 1200;
    private static final String PKG = "com.dsh.ai";
    private long lastKick = 0;

    private Handler h;
    private Object mgr;
    private Class<?> rmClass;
    private volatile int lastMask = -99999;
    private volatile int lastBatt = -99999;
    private static boolean bootSaid = false;
    private volatile boolean polling = true;

    /** 原厂合盖广播：android.intent.action.MASK_CHANGED + KEYCODE_MASK_CLOSE。
     *  收到就抢回前台（分两次，确保晚于原厂那次 startActivity）。 */
    private final BroadcastReceiver maskChangedRx = new BroadcastReceiver() {
        @Override public void onReceive(Context c, Intent i) {
            try {
                if (i.getBooleanExtra("KEYCODE_MASK_CLOSE", false)) {
                    log("MASK_CHANGED close -> 抢回前台");
                    h.postDelayed(new Runnable() { public void run() { bringFront(); } }, 300);
                    h.postDelayed(new Runnable() { public void run() { bringFront(); } }, 1000);
                }
            } catch (Throwable t) { log("maskChangedRx fail " + t); }
        }
    };
    private Thread poller;

    private final BroadcastReceiver maskRx = new BroadcastReceiver() {
        @Override public void onReceive(Context c, Intent i) {
            try {
                int m = i.getIntExtra("maskState", -12345);
                log("MASK_RX " + i.getExtras() + " state=" + m);
                if (m == MASK_DOWN) h.post(new Runnable() { public void run() { bringFront(); } });
                else if (m == MASK_OPEN) h.post(new Runnable() { public void run() { goHome(); } });
            } catch (Throwable t) { log("maskRx fail: " + t); }
        }
    };

    private void bringFront() {
        try {
            Intent i = new Intent(this, MainActivity.class);
            i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK
                    | Intent.FLAG_ACTIVITY_REORDER_TO_FRONT
                    | Intent.FLAG_ACTIVITY_SINGLE_TOP);
            startActivity(i);
            log("MASK_DOWN -> bringFront");
        } catch (Throwable t) { log("bringFront fail: " + t); }
    }

    private void goHome() {
        try {
            Intent i = new Intent(Intent.ACTION_MAIN);
            i.addCategory(Intent.CATEGORY_HOME);
            i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            startActivity(i);
            log("MASK_OPEN -> home");
        } catch (Throwable t) { log("goHome fail: " + t); }
    }

    private void initSdk() {
        try {
            dalvik.system.DexClassLoader cl = new dalvik.system.DexClassLoader(
                    "/system/app/robot-test-sdk.apk",
                    getDir("dex", 0).getAbsolutePath(), null, getClassLoader());
            rmClass = cl.loadClass("com.efrobot.library.RobotManager");
            mgr = rmClass.getMethod("getInstance", android.content.Context.class).invoke(null, this);
            log("SDK OK (service)");
            try {
                rmClass.getMethod("setMaskStateSwitch", int.class).invoke(mgr, 1);
                log("maskSwitch ON");
            } catch (Throwable t3) { log("maskSwitch fail: " + t3); }
            try {
                Class<?> rs = cl.loadClass("com.efrobot.library.RobotState");
                log("MASK consts C=" + rs.getField("MASK_STATE_CLOSE").getInt(null)
                        + " M=" + rs.getField("MASK_STATE_MIDDLE").getInt(null)
                        + " O=" + rs.getField("MASK_STATE_OPEN").getInt(null));
            } catch (Throwable t2) { log("const fail: " + t2); }
        } catch (Throwable t) { log("SDK fail (service): " + t); }
    }

    private void log(String s) {
        try {
            String line = (System.currentTimeMillis() % 100000) + " " + s + "\n";
            File f = new File(getCacheDir(), "mask.log");
            FileWriter w = new FileWriter(f, true);
            w.write(line);
            w.close();
            try {
                File pub = new File("/sdcard/ai.log");
                if (pub.length() > 512 * 1024) pub.delete();
                FileWriter w2 = new FileWriter(pub, true);
                w2.write(line);
                w2.close();
            } catch (Throwable ignored) { }
        } catch (Throwable t) { }
    }

    @Override public void onCreate() {
        super.onCreate();
        h = new Handler();
        Notification.Builder b = new Notification.Builder(this)
                .setSmallIcon(android.R.drawable.ic_btn_speak_now)
                .setContentTitle("AI 对话系统")
                .setContentText("等待面罩拉下");
        PendingIntent pi = PendingIntent.getActivity(this, 0,
                new Intent(this, MainActivity.class), 0);
        b.setContentIntent(pi);
        startForeground(1001, b.getNotification());
        try { registerReceiver(maskRx, new IntentFilter("com.efrobot.robot.action.MASKSTATE_UPDATE")); } catch (Throwable t) { }
        try { registerReceiver(maskChangedRx, new IntentFilter("android.intent.action.MASK_CHANGED")); } catch (Throwable t) { }
        try {
            registerReceiver(new BroadcastReceiver() {
                @Override public void onReceive(Context c, Intent i) {
                    String t = i.getStringExtra("text");
                    if (t != null && t.length() > 0) say(KioskService.this, t);
                }
            }, new IntentFilter("com.dsh.ai.SAY"));
        } catch (Throwable t) { }
        cancelLegacyRespawn();
        // 原厂 speech 被拿掉后，开机问候改由我们自己说（每次开机只说一次）
        try {
            if (!bootSaid && android.os.SystemClock.elapsedRealtime() < 180000) {
                bootSaid = true;
                h.postDelayed(new Runnable() { public void run() {
                    say(KioskService.this, "小胖启动啦，随时待命～");
                }}, 12000);
            }
        } catch (Throwable t) { }
        initSdk();
        poller = new Thread(new Runnable() { public void run() {
            while (polling) {
                try {
                    if (mgr != null) {
                        final int m = (Integer) rmClass.getMethod("getMaskState").invoke(mgr);
                        if (m != lastMask) {
                            lastMask = m;
                            log("MASK -> " + m);
                            if (m == MASK_DOWN) h.post(new Runnable() { public void run() { bringFront(); } });
                            else if (m == MASK_OPEN) h.post(new Runnable() { public void run() { goHome(); } });
                        }
                        // 充电状态变化时说一句（原厂 speech 删掉后这条提示由我们出）
                        try {
                            int bs = (Integer) rmClass.getMethod("getBatteryState").invoke(mgr);
                            if (bs != lastBatt) {
                                if (lastBatt != -99999) {
                                    if (bs == 3) say(KioskService.this, "开始充电啦，充满我叫你～");
                                    else if (bs == 5) say(KioskService.this, "电充满啦～");
                                }
                                lastBatt = bs;
                            }
                        } catch (Throwable ignored) { }
                        // 合盖时原厂会把自己的脸（cn.efrobot.speech/output.view）顶到前台，这里把它踹下去
                        long now = System.currentTimeMillis();
                        if (now - lastKick > KICK_MS) {
                            String top = topPackage();
                            boolean vendorFace = "cn.efrobot.speech".equals(top) || "com.efrobot.robot.core".equals(top);
                            // 拿不到 top 就用「我们的界面还在不在前台」判断（visible 是 MainActivity 的 onResume/onPause 标记）
                            boolean offUs = (top == null) ? !MainActivity.visible : !PKG.equals(top);
                            boolean lidClosed = (lastMask == MASK_DOWN);
                            if (vendorFace || (lidClosed && offUs)) {
                                lastKick = now;
                                log("KICK top=" + top + " mask=" + lastMask + " visible=" + MainActivity.visible);
                                h.post(new Runnable() { public void run() { bringFront(); } });
                            }
                        }
                    }
                } catch (Throwable t) { }
                try { Thread.sleep(200); } catch (InterruptedException e) { return; }
            }
        }});
        poller.setDaemon(true);
        poller.start();
    }

    /** 清理历史版本留下的「复活闹钟」——功能已移除，这里只把老闹钟取消掉（一次性）。
     *  以前挂的是每 6 秒重复的 startActivity/广播闹钟，会把前台反复抢回来，现在已经不要了。 */
    private void cancelLegacyRespawn() {
        try {
            android.app.AlarmManager am = (android.app.AlarmManager) getSystemService(ALARM_SERVICE);
            android.content.Intent act = new android.content.Intent(this, MainActivity.class);
            act.addFlags(android.content.Intent.FLAG_ACTIVITY_NEW_TASK
                    | android.content.Intent.FLAG_ACTIVITY_SINGLE_TOP);
            am.cancel(android.app.PendingIntent.getActivity(
                    this, 9, act, android.app.PendingIntent.FLAG_UPDATE_CURRENT));
        } catch (Throwable ignored) { }
        try {
            android.app.AlarmManager am = (android.app.AlarmManager) getSystemService(ALARM_SERVICE);
            android.content.Intent i = new android.content.Intent();
            i.setClassName(this, "com.dsh.ai.RespawnReceiver");
            i.setAction("com.dsh.ai.RESPAWN");
            am.cancel(android.app.PendingIntent.getBroadcast(
                    this, 9, i, android.app.PendingIntent.FLAG_UPDATE_CURRENT));
            am.cancel(android.app.PendingIntent.getBroadcast(
                    this, 10, i, android.app.PendingIntent.FLAG_UPDATE_CURRENT));
        } catch (Throwable ignored) { }
    }

    /** 静态日志：写到 /sdcard/ai.log，adb 能看。 */
    static void logPub(String s) {
        try {
            java.io.File f = new java.io.File("/sdcard/ai.log");
            if (f.length() > 512 * 1024) f.delete();
            java.io.FileWriter w = new java.io.FileWriter(f, true);
            w.write((System.currentTimeMillis() % 100000) + " " + s + "\n");
            w.close();
        } catch (Throwable ignored) { }
    }

    /** 用我们自己的 TTS（WSL :8000）说一句话；后台线程，失败只记日志。
     *  原厂 speech 包已经被拿掉，开机/回充这些提示音改由这里出。 */
    public static void say(final Context ctx, final String text) {
        new Thread(new Runnable() { public void run() {
            java.io.File out = null;
            try {
                String ttsUrl = ctx.getSharedPreferences("cfg", 0)
                        .getString("tts", "http://192.168.22.132:8000/v1/audio/speech");
                String voice = ctx.getSharedPreferences("cfg", 0).getString("voice", "dania");
                org.json.JSONObject b = new org.json.JSONObject();
                b.put("model", "kokoro");
                b.put("voice", voice);
                b.put("input", text);
                b.put("response_format", "mp3");
                byte[] payload = b.toString().getBytes("UTF-8");
                java.net.HttpURLConnection c =
                        (java.net.HttpURLConnection) new java.net.URL(ttsUrl).openConnection();
                c.setDoOutput(true);
                c.setRequestMethod("POST");
                c.setRequestProperty("Content-Type", "application/json; charset=utf-8");
                c.setFixedLengthStreamingMode(payload.length);
                c.setConnectTimeout(6000);
                c.setReadTimeout(60000);
                java.io.OutputStream os = c.getOutputStream();
                os.write(payload);
                os.flush();
                os.close();
                if (c.getResponseCode() < 200 || c.getResponseCode() >= 300) {
                    logPub("SAY http " + c.getResponseCode() + " " + text);
                    return;
                }
                String ct = c.getContentType();
                out = new java.io.File(ctx.getCacheDir(),
                        (ct != null && ct.contains("mpeg")) ? "say.mp3" : "say.wav");
                java.io.InputStream is = c.getInputStream();
                java.io.FileOutputStream fo = new java.io.FileOutputStream(out);
                byte[] buf = new byte[8192];
                int n;
                while ((n = is.read(buf)) > 0) fo.write(buf, 0, n);
                fo.close();
                is.close();
                MediaPlayer mp = new MediaPlayer();
                mp.setDataSource(out.getAbsolutePath());
                mp.prepare();
                mp.start();
                logPub("SAY ok " + text);
                final MediaPlayer m = mp;
                mp.setOnCompletionListener(new MediaPlayer.OnCompletionListener() {
                    public void onCompletion(MediaPlayer x) { try { x.release(); } catch (Throwable ignored) { } }
                });
            } catch (Throwable t) {
                logPub("SAY fail " + t + " / " + text);
            }
        }}).start();
    }

    /** 当前前台是哪个包（拿不到返回 null）。 */
    private String topPackage() {
        try {
            android.app.ActivityManager am =
                    (android.app.ActivityManager) getSystemService(ACTIVITY_SERVICE);
            java.util.List<android.app.ActivityManager.RunningTaskInfo> t = am.getRunningTasks(1);
            if (t != null && !t.isEmpty() && t.get(0).topActivity != null) {
                return t.get(0).topActivity.getPackageName();
            }
        } catch (Throwable ignore) { }
        return null;
    }

    @Override public int onStartCommand(Intent i, int flags, int startId) {
        return START_STICKY;
    }

    @Override public IBinder onBind(Intent i) { return null; }
}
