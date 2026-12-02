package com.dsh.robotctl;

import android.app.Activity;
import android.content.Context;
import android.os.Bundle;
import android.os.Handler;
import android.util.Log;
import dalvik.system.DexClassLoader;
import java.io.File;
import java.io.FileWriter;
import java.lang.reflect.Method;

public class MainActivity extends Activity {
    private final StringBuilder sb = new StringBuilder();
    private Handler h;
    private Object mgr, head, wheel;
    private Class<?> rmClass;

    private void log(String s) { sb.append(s).append("\n"); Log.i("ROBOTCTL", s); }
    private int call(String m) { try { return (Integer) rmClass.getMethod(m).invoke(mgr); } catch (Throwable t) { return -1; } }
    private String wh() {
        return "Lspd=" + call("getLeftWheelSpeed") + " Rspd=" + call("getRightWheelSpeed")
             + " Ldir=" + call("getLeftWheelDirection") + " Rdir=" + call("getRightWheelDirection");
    }
    private String hd() {
        return "angle=" + call("getHeadAngle") + " state=" + call("getHeadState")
             + " key=" + call("getHeadKeyState") + " elec=" + call("getHeadMotorElectricity");
    }
    private void later(Runnable r, long ms) { h.postDelayed(r, ms); }

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        h = new Handler();
        try {
            DexClassLoader cl = new DexClassLoader("/system/app/robot-test-sdk.apk",
                    getDir("dex", 0).getAbsolutePath(), null, getClassLoader());
            rmClass = cl.loadClass("com.efrobot.library.RobotManager");
            mgr = rmClass.getMethod("getInstance", Context.class).invoke(null, this);
            log("mgr=" + mgr);
            later(new Runnable(){ public void run(){ probe(); } }, 2000);
        } catch (Throwable t) { log("INIT ERR " + t); save(); finish(); }
    }

    private void probe() {
        try { call("getHeadAngle"); } catch (Throwable t) {}
        later(new Runnable(){ public void run(){
            try {
                head = rmClass.getMethod("getHeadInstance").invoke(mgr);
                wheel = rmClass.getMethod("getWheelInstance").invoke(mgr);
            } catch (Throwable t) { log("GET ERR " + t); }
            later(new Runnable(){ public void run(){ wheelTest(); } }, 400);
        }}, 400);
    }

    private void wheelTest() {
        log("WHEEL BEFORE " + wh());
        try {
            wheel.getClass().getMethod("moveFront", int.class).invoke(wheel, 30);
            log("moveFront(30)");
        } catch (Throwable t) { log("WF ERR " + t); }
        later(new Runnable(){ public void run(){
            log("WHEEL DURING " + wh());
            try { wheel.getClass().getMethod("stop").invoke(wheel); } catch (Throwable t) {}
            later(new Runnable(){ public void run(){
                log("WHEEL AFTER " + wh());
                headTest();
            }}, 400);
        }}, 700);
    }

    private void headTest() {
        log("HEAD BEFORE " + hd());
        try { head.getClass().getMethod("moveLeft").invoke(head); log("head moveLeft()"); }
        catch (Throwable t) { log("HL ERR " + t); }
        later(new Runnable(){ public void run(){
            log("HEAD DURING " + hd());
            try { head.getClass().getMethod("stop").invoke(head); } catch (Throwable t) {}
            later(new Runnable(){ public void run(){
                log("HEAD AFTER " + hd());
                save(); finish();
            }}, 400);
        }}, 1500);
    }

    private void save() {
        try { FileWriter fw = new FileWriter(new File(getFilesDir(), "log.txt")); fw.write(sb.toString()); fw.close(); }
        catch (Throwable t) { Log.e("ROBOTCTL", "save " + t); }
    }
}
