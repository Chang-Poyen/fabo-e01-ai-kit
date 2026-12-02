package com.dsh.ai;

import android.app.Notification;
import android.app.PendingIntent;
import android.app.Service;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.IntentFilter;
import android.content.Intent;
import android.os.Handler;
import android.os.IBinder;

import java.io.File;
import java.io.FileWriter;

public class KioskService extends Service {
    private static final int MASK_DOWN = 0; // MASK_STATE_CLOSE
    private static final int MASK_OPEN = 2; // MASK_STATE_OPEN

    private Handler h;
    private Object mgr;
    private Class<?> rmClass;
    private volatile int lastMask = -99999;
    private volatile boolean polling = true;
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
            File f = new File(getCacheDir(), "mask.log");
            FileWriter w = new FileWriter(f, true);
            w.write((System.currentTimeMillis() % 100000) + " " + s + "\n");
            w.close();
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
                    }
                } catch (Throwable t) { }
                try { Thread.sleep(200); } catch (InterruptedException e) { return; }
            }
        }});
        poller.setDaemon(true);
        poller.start();
    }

    @Override public int onStartCommand(Intent i, int flags, int startId) {
        return START_STICKY;
    }

    @Override public IBinder onBind(Intent i) { return null; }
}
