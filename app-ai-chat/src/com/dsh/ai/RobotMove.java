package com.dsh.ai;

import android.content.Context;

import org.json.JSONObject;

import java.util.regex.Matcher;
import java.util.regex.Pattern;

import dalvik.system.DexClassLoader;

/**
 * 下位機動作控制：透過廠商 SDK（/system/app/robot-test-sdk.apk，DexClassLoader 反射）
 * 驅動 WheelManager。
 *
 * 模型在回覆裡附一行 JSON：
 *   {"move":{"dir":"forward","speed":80,"ms":1000}}
 * dir ∈ forward | back | left | right | stop
 * 解析後由本類執行，並在 ms 後自動停（安全兜底）。
 */
public final class RobotMove {

    /** 動作指令：kind = wheel | head | wing。 */
    public static class Cmd {
        public String kind = "wheel";
        public String dir;
        public int speed = 60;
        public int ms = 1000;
        public int angle = -1;
        /** 定距移動：單位 mm，>0 才生效（走 265/266）。 */
        public int dist = 0;
        /** 定角轉向：單位度，1~360，>0 才生效（走 263/264）。 */
        public int turn = -1;
        @Override public String toString() {
            return kind + " " + dir + " speed=" + speed + " ms=" + ms
                    + (angle >= 0 ? (" angle=" + angle) : "")
                    + (dist > 0 ? (" dist=" + dist + "mm") : "")
                    + (turn > 0 ? (" turn=" + turn + "deg") : "");
        }
    }

    /** 從回覆裡抓 JSON；抓不到返回 null。 */
    private static final Pattern MOVE_JSON =
            Pattern.compile("\\{\\s*\"(move|act)\"\\s*:\\s*\\{[^}]*\\}\\s*\\}", Pattern.CASE_INSENSITIVE);

    /* ---------------- 串口直驅（繞過廠商服務） ---------------- */
    private static final int T_WHEEL = 3077;
    private static final int W_FWD = 257, W_LEFT = 258, W_RIGHT = 259, W_BACK = 260;
    private static final int W_STOP = 261;
    private java.io.FileOutputStream serial;
    private volatile boolean serialOk = false;

    private boolean openSerial() {
        if (serialOk && serial != null) return true;
        try {
            serial = new java.io.FileOutputStream("/dev/ttyS1");
            serialOk = true;
            return true;
        } catch (Throwable t) {
            serialOk = false;
            return false;
        }
    }

    private static byte[] frame(int target, int direction, byte[] body, int bodyLen) {
        int len = 2 + 2 + bodyLen;
        byte[] payload = new byte[len];
        payload[0] = (byte) (target >> 8); payload[1] = (byte) target;
        payload[2] = (byte) (direction >> 8); payload[3] = (byte) direction;
        for (int i = 0; i < body.length && i < bodyLen; i++) payload[4 + i] = body[i];
        int ln = len + 5;
        int chk = ((ln >> 8) + (ln & 0xff));
        for (byte b : payload) chk += (b & 0xff);
        chk &= 0xff;
        java.io.ByteArrayOutputStream out = new java.io.ByteArrayOutputStream();
        out.write(0xFD); out.write((ln >> 8) & 0xff); out.write(ln & 0xff);
        for (int i = 0; i < len; i++) writeEscaped(out, payload[i] & 0xff);
        writeEscaped(out, chk);
        out.write(0xF8);
        return out.toByteArray();
    }

    private static void writeEscaped(java.io.ByteArrayOutputStream out, int b) {
        if (b == 0xFD) { out.write(0xFE); out.write(0x7D); }
        else if (b == 0xF8) { out.write(0xFE); out.write(0x78); }
        else if (b == 0xFE) { out.write(0xFE); out.write(0x7E); }
        else out.write(b);
    }

    /** 串口直接下發輪子指令；speed 0..400。 */
    /**
     * 前後方向 = 協議原義，不做任何對調。
     * 2026-12-02 實測更正：本機車頭前進 = 協議 257（W_FWD），後退 = 260（W_BACK）。
     * 之前這裡硬編碼反向（forward→260），導致說「往前走」反而倒退，現已移除。
     * 串口 / rawWheels / SDK moveFront 三條路徑方向現在一致。
     */
    private static final int DIR_FORWARD = W_FWD;   // 257 車頭前進
    private static final int DIR_BACK = W_BACK;     // 260 後退

    private boolean serialWheel(int dir, int speed) {
        return serialWheel(dir, speed, true);
    }

    /**
     * 下發一幀輪子指令。newTask=false 是「心跳幀」：和協議裡 type:"heart" 一樣，
     * 只刷新任務、不重新計時（原廠 500 ms 補發一次，見 WheelTask.setIsNewTask）。
     */
    private boolean serialWheel(int dir, int speed, boolean newTask) {
        if (!openSerial()) return false;
        try {
            byte[] body = (dir == W_STOP)
                    ? new byte[0]
                    : new byte[] { (byte) (speed >> 8), (byte) speed, (byte) (newTask ? 1 : 0) };
            serial.write(frame(T_WHEEL, dir, body, dir == W_STOP ? 4 : 6));
            serial.flush();
            if (newTask) log0("serial dir=" + dir + " speed=" + speed);
            return true;
        } catch (Throwable t) {
            serialOk = false;
            return false;
        }
    }

    /**
     * 定距移動：265 前進 / 266 後退。
     * body = speed(2) distance(2) newTask(1) + 3 保留位 → payload 12 bytes。
     * 單位 mm（下位機側常數 7.03546 count/mm、輪距 447mm）。
     */
    private boolean serialWheelDist(boolean front, int mm, int speed) {
        if (!openSerial()) return false;
        try {
            int s = Math.max(0, Math.min(400, speed));
            int d = Math.max(10, Math.min(60000, mm));
            serial.write(frame(T_WHEEL, front ? 265 : 266, new byte[] {
                    (byte) (s >> 8), (byte) s, (byte) (d >> 8), (byte) d, 1, 0, 0, 0 }, 8));
            serial.flush();
            log0("serial dist dir=" + (front ? 265 : 266) + " speed=" + s + " dist=" + d + "mm");
            return true;
        } catch (Throwable t) { serialOk = false; return false; }
    }

    /** 定角轉向：263 左轉 / 264 右轉，body = speed(2) angle(2) newTask(1)。單位：度。 */
    private boolean serialWheelTurn(boolean left, int deg, int speed) {
        if (!openSerial()) return false;
        try {
            int s = Math.max(0, Math.min(400, speed));
            int a = Math.max(1, Math.min(360, deg));
            serial.write(frame(T_WHEEL, left ? 263 : 264, new byte[] {
                    (byte) (s >> 8), (byte) s, (byte) (a >> 8), (byte) a, 1, 0, 0, 0 }, 8));
            serial.flush();
            log0("serial turn dir=" + (left ? 263 : 264) + " speed=" + s + " angle=" + a);
            return true;
        } catch (Throwable t) { serialOk = false; return false; }
    }

    /** 定距心跳：同一幀補發、newTask=0；窗口按「speed ≈ mm/s」估 2 倍，到期只停止補發（不剎車）。 */
    private void startDistHeartbeat(int dir, int speed, int mm) {
        int s = Math.max(0, Math.min(400, speed));
        int d = Math.max(10, Math.min(60000, mm));
        long window = (long) (d * 1000.0 / Math.max(20, s)) * 2 + 2000;
        startHeartbeat(dir, new byte[] { (byte) (s >> 8), (byte) s, (byte) (d >> 8), (byte) d, 0, 0, 0, 0 },
                8, window, false);
    }

    /** 定角心跳：角速度 2v/轮距(447mm)，窗口同样给 2 倍余量。 */
    private void startTurnHeartbeat(int dir, int speed, int deg) {
        int s = Math.max(0, Math.min(400, speed));
        int a = Math.max(1, Math.min(360, deg));
        double degPerSec = Math.max(8.0, 2.0 * s / 447.0 * 57.29578);
        long window = (long) (a / degPerSec * 1000) * 2 + 2000;
        startHeartbeat(dir, new byte[] { (byte) (s >> 8), (byte) s, (byte) (a >> 8), (byte) a, 0, 0, 0, 0 },
                8, window, false);
    }

    /** 里程計數（下位機 0x0502 回報；7.03546 count/mm）。SDK 未就緒回 -1。 */
    public int odom() {
        return i("getWheelFeedback");   // -999 = SDK 未就绪
    }

    /* ---------------- 心跳：每 500 ms 補發同一幀 ----------------
     * 下位機收不到刷新就自己停（實測連續走約 2 秒就停）。原廠做法是每 500 ms 補發同一幀，
     * 但把 newTask 位改成 0（WheelTask.setIsNewTask(false) / type:"heart"）。定距 265/266
     * 同樣要補發，否則 1 米的指令只會走 ~0.3 米就停住。
     */
    private final android.os.Handler HB = new android.os.Handler(android.os.Looper.getMainLooper());
    private Runnable hbTask;
    private int hbDir = -1, hbBodyLen = 6, hbCount = 0;
    private byte[] hbBody = null;
    private long hbDeadline;
    private boolean hbStopOnExpire = true;   // 计时走：到期还发 261；定距：到期只停止补发

    private void startHeartbeat(int dir, int speed, int ms) {
        startHeartbeat(dir, new byte[] { (byte) (speed >> 8), (byte) speed, 0 }, 6,
                Math.max(500, ms) + 1500, true);
    }

    private void startHeartbeat(int dir, byte[] body, int bodyLen, long windowMs, boolean stopOnExpire) {
        stopHeartbeat();
        hbDir = dir; hbBody = body; hbBodyLen = bodyLen; hbCount = 0;
        hbStopOnExpire = stopOnExpire;
        hbDeadline = android.os.SystemClock.elapsedRealtime() + Math.max(1000, windowMs);
        hbTask = new Runnable() { public void run() {
            if (android.os.SystemClock.elapsedRealtime() >= hbDeadline) {
                hbTask = null;
                if (hbStopOnExpire) serialWheel(W_STOP, 0);
                log0("hb 到期 dir=" + hbDir + " beats=" + hbCount + (hbStopOnExpire ? " 已停车" : " 停止补发"));
                return;
            }
            hbCount++;
            try {
                byte[] b = new byte[hbBodyLen];
                System.arraycopy(hbBody, 0, b, 0, Math.min(hbBody.length, hbBodyLen));
                b[hbBodyLen - 4 > 0 ? hbBodyLen - 4 : 0] = 0;   // newTask = 0
                serial.write(frame(T_WHEEL, hbDir, b, hbBodyLen));
                serial.flush();
            } catch (Throwable t) { serialOk = false; }
            log0("hb " + hbCount + " dir=" + hbDir);
            if (hbTask != null) HB.postDelayed(hbTask, 500);
        }};
        HB.postDelayed(hbTask, 500);
    }

    /** 停止心跳（停車、改走定距、切手動時呼叫）。 */
    public void stopHeartbeat() {
        if (hbTask != null) { HB.removeCallbacks(hbTask); hbTask = null; }
    }

    public String odomTrace() {
        int v = odom();
        if (v == -999) return "odom=ERR";
        // 计数是 32 位无符号，跨过 2^31 后读出来是负数，所以只把 -999 当错误
        long counts = v & 0xFFFFFFFFL;
        return "odom=" + counts + " (" + String.format(java.util.Locale.US, "%.1f", counts / 7.03546) + "mm)";
    }

    /** 簡單日誌回調（由 App 注入，寫到 ai.log）。 */
    public interface Logger { void log(String s); }
    private static Logger LOGGER = null;
    public static void setLogger(Logger l) { LOGGER = l; }
    private static void log0(String s) { if (LOGGER != null) LOGGER.log("MOVE " + s); }

    public boolean serialAvailable() { return openSerial(); }

    private static final int H_MOVE = 268, H_STOP = 269, WING_MOVE = 270, WING_STOP = 271;
    private static final int T_CONTROL = 3073, D_LED = 1538;

    /** 燈帶亮度 0~100（串口 T_CONTROL/LED）。 */
    public boolean setLed(int brightness) {
        if (!openSerial()) return false;
        try {
            int b = Math.max(0, Math.min(100, brightness));
            serial.write(frame(T_CONTROL, D_LED, new byte[] { (byte) b }, 5));
            serial.flush();
            return true;
        } catch (Throwable t) { serialOk = false; return false; }
    }

    private boolean serialHead(int angle, int speed) {
        if (!openSerial()) return false;
        try {
            serial.write(frame(T_WHEEL, H_MOVE, new byte[] { (byte) (speed & 0xff), (byte) (angle & 0xff) }, 6));
            serial.flush();
            return true;
        } catch (Throwable t) { serialOk = false; return false; }
    }

    private boolean serialWings(int lSpeed, int lAngle, int rSpeed, int rAngle) {
        if (!openSerial()) return false;
        try {
            serial.write(frame(T_WHEEL, WING_MOVE, new byte[] {
                    (byte) (lSpeed & 0xff), (byte) (lAngle & 0xff),
                    (byte) (rSpeed & 0xff), (byte) (rAngle & 0xff) }, 8));
            serial.flush();
            return true;
        } catch (Throwable t) { serialOk = false; return false; }
    }

    private boolean serialHeadStop() {
        if (!openSerial()) return false;
        try { serial.write(frame(T_WHEEL, H_STOP, new byte[0], 4)); serial.flush(); return true; }
        catch (Throwable t) { serialOk = false; return false; }
    }

    private boolean serialWingsStop() {
        if (!openSerial()) return false;
        try { serial.write(frame(T_WHEEL, WING_STOP, new byte[0], 4)); serial.flush(); return true; }
        catch (Throwable t) { serialOk = false; return false; }
    }

    private Object wheel;
    private Class<?> wheelClass;
    private Object mgr;
    private Class<?> rmClass;
    private Object nav;
    private Class<?> navClass;
    private Object pile;
    private Class<?> pileClass;
    private Object head, wing;
    private Class<?> headClass, wingClass;
    private volatile boolean ready = false;

    public boolean init(Context ctx) {
        try {
            DexClassLoader cl = new DexClassLoader("/system/app/robot-test-sdk.apk",
                    ctx.getDir("dexmove", 0).getAbsolutePath(), null, ctx.getClassLoader());
            rmClass = cl.loadClass("com.efrobot.library.RobotManager");
            mgr = rmClass.getMethod("getInstance", Context.class).invoke(null, ctx);
            wheel = rmClass.getMethod("getWheelInstance").invoke(mgr);
            wheelClass = wheel.getClass();
            // 綁定機器人控制服務（沒連上時所有動作指令都不會生效）
            try { rmClass.getMethod("connectRobotControlService").invoke(mgr); } catch (Throwable ignored) { }
            for (int k = 0; k < 15 && !connected(); k++) {
                try { Thread.sleep(200); } catch (InterruptedException ignored) { }
            }
            nav = rmClass.getMethod("getNavigationInstance").invoke(mgr);
            navClass = nav.getClass();
            pile = rmClass.getMethod("getChargingPileInstance").invoke(mgr);
            pileClass = pile.getClass();
            head = rmClass.getMethod("getHeadInstance").invoke(mgr);
            headClass = head.getClass();
            wing = rmClass.getMethod("getWingInstance").invoke(mgr);
            wingClass = wing.getClass();
            ready = wheelClass.getMethod("moveFront", int.class) != null;
            return true;
        } catch (Throwable t) {
            ready = false;
            return false;
        }
    }

    public boolean isReady() { return ready && wheel != null; }

    /** SDK 是否已連上機器人控制服務。 */
    public boolean connected() {
        try { return (Boolean) rmClass.getMethod("hasConnect").invoke(mgr); }
        catch (Throwable t) { return false; }
    }

    private int i(String m) {
        try { return (Integer) rmClass.getMethod(m).invoke(mgr); } catch (Throwable t) { return -999; }
    }

    private boolean z(String m) {
        try { return (Boolean) rmClass.getMethod(m).invoke(mgr); } catch (Throwable t) { return false; }
    }

    /** 全部狀態讀取器（由 SDK 自動盤點生成，共 105 個）。 */
    private static final String[] PROBE_GETTERS = {
            "getAesKey", "getArmSN", "getArmVersion", "getBatteryLevel",
            "getBatteryState", "getBatteryVoltage", "getBindChargingPile", "getBootUpReason",
            "getBuildMapState", "getChargingPileDate", "getChargingPileElectric", "getChargingPileFrequency",
            "getChargingPileId", "getChargingPileLimit", "getChargingPileNum", "getChargingPileSN",
            "getChargingPileVersion", "getChargingPileVoltage", "getDanceState", "getDiyState",
            "getElectric", "getHasConnectedPile", "getHeadActivePassiveState", "getHeadAngle",
            "getHeadKeyState", "getHeadMotorElectricity", "getHeadState", "getHumidity",
            "getInitInfraredState", "getLastPackageName", "getLeftWheelActivePassiveState", "getLeftWheelDirection",
            "getLeftWheelMotorElectricity", "getLeftWheelSpeed", "getLeftWheelState", "getLeftWheelSuspendState",
            "getLeftWingActivePassiveState", "getLeftWingAngle", "getLeftWingState", "getLinuxSaveNumber",
            "getMainBoardPower", "getMapState", "getMaskState", "getMaskStateSwitch",
            "getMotorDriverSN", "getMotorDriverVersion", "getMotorPower", "getNavigationScene",
            "getNavigationState", "getOldChargingPileVersion", "getPadPower", "getPeculiarSmell",
            "getPm2_5", "getPowerKeyState", "getProjectorBluePlus", "getProjectorFactoryInfoAndVersion",
            "getProjectorGreenPlus", "getProjectorHotCloseTime", "getProjectorPower", "getProjectorPrepareComplete",
            "getProjectorRedPlus", "getProjectorState", "getProjectorState3dModel", "getProjectorTemperatureState",
            "getPublicKey", "getPurifierFanSpeed", "getPurifierState", "getPurifierWorkTime",
            "getRightWheelActivePassiveState", "getRightWheelDirection", "getRightWheelMotorElectricity", "getRightWheelSpeed",
            "getRightWheelState", "getRightWheelSuspendState", "getRightWingActivePassiveState", "getRightWingAngle",
            "getRightWingState", "getRobotDiagnosisCmdOnOff", "getRobotLocation", "getRobotMD5State",
            "getRobotMemberCountDownTime", "getRobotMemberState", "getRobotName", "getRobotNumber",
            "getRobotStateWheelElectricity", "getRobotTimeDifference", "getRobotUpLoadPath", "getRobotUpLoadPathPrepare",
            "getRobotUpLoadSwitchState", "getRobotVersion", "getSettingWheelsState", "getSosKeyState",
            "getSpeechModel", "getSpeechModelTiming", "getTemperature", "getToken",
            "getTrayState", "getUltSN", "getUltVersion", "getUpdateCurrentState",
            "getVersionLegality", "getVideoService", "getWheelCalibrationFeedback", "getWheelFeedback",
            "getWingMotorElectricity"
    };

    /** 全量探測：把所有狀態讀一遍（供外設盤點/Agent 工具使用）。 */
    public String dumpAll() {
        if (!isReady()) return "PROBE not-ready";
        StringBuilder sb = new StringBuilder();
        for (String g : PROBE_GETTERS) {
            String v;
            try { v = String.valueOf(rmClass.getMethod(g).invoke(mgr)); }
            catch (Throwable t) { v = "ERR"; }
            sb.append("PROBE ").append(g).append('=').append(v).append('\n');
        }
        sb.append("PROBE managers wheel=").append(wheel != null)
          .append(" head=").append(head != null)
          .append(" wing=").append(wing != null)
          .append(" nav=").append(nav != null)
          .append(" pile=").append(pile != null)
          .append(" serial=").append(serialAvailable());
        return sb.toString();
    }

    /** 讀取與「能不能動」相關的狀態，用來診斷「說好卻不動」。 */
    public String diag() {
        if (!isReady()) return "not ready";
        return "serial=" + serialAvailable() + " conn=" + connected() + " motor=" + i("getMotorPower")
                + " main=" + i("getMainBoardPower")
                + " pad=" + i("getPadPower")
                + " batt=" + i("getBatteryLevel") + "/" + i("getBatteryState")
                + " pile=" + i("getHasConnectedPile")
                + " wheelsSet=" + z("getSettingWheelsState")
                + " mask=" + i("getMaskState")
                + " Lst=" + i("getLeftWheelState") + " Rst=" + i("getRightWheelState")
                + " Lsus=" + i("getLeftWheelSuspendState") + " Rsus=" + i("getRightWheelSuspendState")
                + " Ldir=" + i("getLeftWheelDirection") + " Rdir=" + i("getRightWheelDirection")
                + " Lap=" + i("getLeftWheelActivePassiveState")
                + " Rap=" + i("getRightWheelActivePassiveState")
                + " Lsus=" + i("getLeftWheelSuspendState") + " Rsus=" + i("getRightWheelSuspendState")
                + " tray=" + i("getTrayState") + " pwrKey=" + i("getPowerKeyState")
                + " sos=" + i("getSosKeyState") + " wheelElec=" + i("getRobotStateWheelElectricity")
                + " hasMap=" + z("hasMap") + " navState=" + i("getNavigationState");
    }

    /** 是否正在充電樁上（在樁上時原廠會鎖住輪子）。 */
    public boolean isDocked() {
        return isReady() && i("getHasConnectedPile") == 1;
    }

    /** 面罩狀態：0=合上 1=半開 2=打開（打開時原廠不允許移動）。 */
    public int maskState() {
        return isReady() ? i("getMaskState") : -1;
    }

    /** 目前是否允許移動：不在樁上、面罩合上。 */
    public String blockReason() {
        if (!isReady()) return "動作模組未就緒";
        // getHasConnectedPile() 在這台機器上不可信（不在樁上也回 1），只作參考
        if (maskState() == 2) return "面罩是打開的（待機姿態）";
        return "";
    }

    /** 有沒有建過地圖（沒有地圖時 outChargingPile 不會動）。 */
    public boolean hasMap() {
        return isReady() && z("hasMap");
    }

    /** 讓機器人自己離開充電樁：先停充電/斷開樁，再走原廠 outChargingPile。 */
    public boolean leaveDock() {
        if (!isReady()) return false;
        try { pileClass.getMethod("stopChargingPile").invoke(pile); } catch (Throwable ignored) { }
        try { pileClass.getMethod("disconnect").invoke(pile); } catch (Throwable ignored) { }
        try {
            navClass.getMethod("outChargingPile").invoke(nav);
            return true;
        } catch (Throwable t) {
            return false;
        }
    }

    /** 若「設置-輪子」被關掉，自動打開（這是原廠 App 裡的那個「允許移動」開關）。 */
    public boolean ensureMovable() {
        if (!isReady()) return false;
        try {
            if (!(Boolean) rmClass.getMethod("getSettingWheelsState").invoke(mgr)) {
                rmClass.getMethod("setSettingWheelsState", boolean.class).invoke(mgr, true);
                return true;   // 剛被打開
            }
        } catch (Throwable ignored) { }
        return false;
    }

    /** 執行（已在後台線程呼叫，反射很輕）。 */
    /** 左右輪直接下發：dir 0=反轉 1=停止 2=正轉。 */
    private boolean rawWheels(int ldir, int rdir, int speed) {
        try {
            wheelClass.getMethod("customLeftWheel", int.class, int.class).invoke(wheel, ldir, speed);
            wheelClass.getMethod("customRightWheel", int.class, int.class).invoke(wheel, rdir, speed);
            return true;
        } catch (Throwable t) {
            return false;
        }
    }

    public boolean exec(Cmd c) {
        if (!isReady() || c == null || c.dir == null) return false;
        if ("nav".equals(c.kind)) return execNav(c);
        if ("led".equals(c.kind)) {
            int b = "off".equals(c.dir) ? 0 : (c.angle >= 0 ? c.angle : 70);
            return setLed(b);
        }
        if ("head".equals(c.kind)) return execHead(c);
        if ("wing".equals(c.kind)) return execWing(c);
        try {
            if ("stop".equals(c.dir)) {
                stopHeartbeat();
                serialWheel(W_STOP, 0);
                rawWheels(1, 1, 0);
                wheelClass.getMethod("stop").invoke(wheel);
                return true;
            }
            if (c.dist > 0 || c.turn > 0) stopHeartbeat();   // 免得上一段走路的心跳把距離指令刷掉
            // 定距 / 定角：下位機自己閉環停車，不需要主執行緒計時 stop
            if (c.dist > 0 && ("forward".equals(c.dir) || "back".equals(c.dir))) {
                if (serialWheelDist("forward".equals(c.dir), c.dist, c.speed)) {
                    startDistHeartbeat("forward".equals(c.dir) ? 265 : 266, c.speed, c.dist);
                    return true;
                }
                try {
                    wheelClass.getMethod("forward".equals(c.dir) ? "moveToFrontByDistance" : "moveToBackByDistance",
                            int.class, int.class).invoke(wheel, c.dist, c.speed);
                    return true;
                } catch (Throwable t) { return false; }
            }
            if (c.turn > 0 && ("left".equals(c.dir) || "right".equals(c.dir))) {
                if (serialWheelTurn("left".equals(c.dir), c.turn, c.speed)) {
                    startTurnHeartbeat("left".equals(c.dir) ? 263 : 264, c.speed, c.turn);
                    return true;
                }
                try {
                    wheelClass.getMethod("left".equals(c.dir) ? "moveToLeftByAngle" : "moveToRightByAngle",
                            int.class, int.class).invoke(wheel, c.speed, c.turn);
                    return true;
                } catch (Throwable t) { return false; }
            }
            int dirCode = "forward".equals(c.dir) ? DIR_FORWARD
                    : "back".equals(c.dir) ? DIR_BACK
                    : "left".equals(c.dir) ? W_LEFT
                    : "right".equals(c.dir) ? W_RIGHT : -1;
            if (dirCode < 0) return false;
            // 串口直驅優先（廠商服務未激活時 SDK 不會真的動）
            boolean ok = serialWheel(dirCode, c.speed);
            if (ok) startHeartbeat(dirCode, c.speed, c.ms);
            if (!ok) {
                ok = "forward".equals(c.dir) ? rawWheels(2, 2, c.speed)
                        : "back".equals(c.dir) ? rawWheels(0, 0, c.speed)
                        : "left".equals(c.dir) ? rawWheels(0, 2, c.speed)
                        : rawWheels(2, 0, c.speed);
            }
            if (!ok) {
                // 退回 SDK 高層 API
                String m = "forward".equals(c.dir) ? "moveFront" : "back".equals(c.dir) ? "moveBack"
                        : "left".equals(c.dir) ? "moveLeft" : "moveRight";
                wheelClass.getMethod(m, int.class).invoke(wheel, c.speed);
                ok = true;
            }
            return ok;
        } catch (Throwable t) {
            return false;
        }
    }

    /** 回充電樁 / 離樁（走原廠導航，無地圖用紅外引導）。 */
    private boolean execNav(Cmd c) {
        boolean ok = false;
        if ("undock".equals(c.dir)) {
            // 1) 停充電、斷開樁（解開 MCU 的輪子鎖）
            try { pileClass.getMethod("stopChargingPile").invoke(pile); log0("undock: stopChargingPile"); }
            catch (Throwable ignored) { }
            try { pileClass.getMethod("disconnect").invoke(pile); log0("undock: disconnect"); }
            catch (Throwable ignored) { }
            try { Thread.sleep(1200); } catch (InterruptedException ignored) { }
            log0("undock before: " + dockState());
            // 2) 倒車退出樁面（樁在車頭方向，離樁＝後退 260；停充電後輪子鎖解除）
            serialWheel(DIR_BACK, 150);
            try { Thread.sleep(2500); } catch (InterruptedException ignored) { }
            serialWheel(W_STOP, 0);
            log0("undock after: " + dockState());
            ok = true;
        } else {
            if (hasMap()) {
                try { navClass.getMethod("goToCharging").invoke(nav); ok = true; } catch (Throwable ignored) { }
            }
            if (!ok) {
                try { navClass.getMethod("goToChargingWithoutMap").invoke(nav); ok = true; } catch (Throwable ignored) { }
            }
            try { navClass.getMethod("connectChargingPile").invoke(nav); } catch (Throwable ignored) { }
        }
        return ok;
    }

    /** 離樁後取樣用：樁連接 + 導航狀態 + 輪速。 */
    public String dockState() {
        if (!isReady()) return "n/a";
        return "pile=" + i("getHasConnectedPile") + " nav=" + i("getNavigationState")
                + " L=" + i("getLeftWheelSpeed") + "/" + i("getLeftWheelDirection")
                + " R=" + i("getRightWheelSpeed") + "/" + i("getRightWheelDirection");
    }

    /** 充電狀態：0 未充、1 線充、2 涓流、3 正常、4 浮充、5 完成；-1 = SDK 未就緒。 */
    public int batteryState() { return isReady() ? i("getBatteryState") : -1; }

    /** 電量百分比：由下位機 MCU 上報（**不是** Android 那個 stub）。-1 = 讀不到。 */
    public int batteryLevel() {
        int v = isReady() ? i("getBatteryLevel") : -1;
        return (v >= 0 && v <= 100) ? v : -1;
    }

    /** 電池電壓 mV（實測 28182 ≈ 28.18 V）。-1 = 讀不到。 */
    public int batteryVoltage() {
        int v = isReady() ? i("getBatteryVoltage") : -1;
        return v > 1000 ? v : -1;
    }

    /** 電池健康/循環之類的附帶指標，原樣返回（可能 -10000）。 */
    public int batteryPerformance() { return isReady() ? i("getBatteryPerformance") : -1; }

    /** 下位機上報的「電量原始值」（index 3 BATTERY_STATUS_ELECTRIC，和百分比不是一回事）。 */
    public int electricRaw() { return isReady() ? i("getElectric") : -1; }

    /** 左右輪當前轉速（負值 = 反轉）。讀不到返回 -1；動作隊列用它判斷「這一段走完沒有」。 */
    public int wheelSpeed(boolean left) {
        if (!isReady()) return -1;
        int v = i(left ? "getLeftWheelSpeed" : "getRightWheelSpeed");
        return v > -1000 ? v : -1;
    }

    /** 重新連上充電樁（undock 裡的 disconnect 之後回樁前要補這一步）。 */
    public boolean connectPile() {
        if (!isReady()) return false;
        try { navClass.getMethod("connectChargingPile").invoke(nav); log0("connectPile ok"); return true; }
        catch (Throwable t) { log0("connectPile fail: " + t); return false; }
    }

    public int navStateInt() { return isReady() ? i("getNavigationState") : -1; }

    /** 系統關機廣播（原廠 ControlManager.shutDown() 就是發這個）。 */
    public boolean powerOff(android.content.Context ctx) {
        // 优先走厂商 SDK 的硬关机：ControlManager.shutDownPower(delayMs) 会下发底层关机任务
        // （ACTION_REQUEST_SHUTDOWN 那个广播在这台机器上没有接收者，发出去没反应）
        try {
            if (mgr != null && rmClass != null) {
                Object cm = rmClass.getMethod("getControlInstance").invoke(mgr);
                cm.getClass().getMethod("shutDownPower", long.class).invoke(cm, 1200L);
                log0("powerOff: SDK shutDownPower(1200ms) sent");
                return true;
            }
        } catch (Throwable t) {
            log0("powerOff sdk fail: " + t);
        }
        try {
            ctx.sendBroadcast(new android.content.Intent(
                    "android.robot.action.ACTION_REQUEST_SHUTDOWN"));
            log0("powerOff: broadcast fallback sent");
            return true;
        } catch (Throwable t) {
            log0("powerOff fail: " + t);
            return false;
        }
    }

    /** 導航狀態（用於日誌）。 */
    public String navState() {
        return isReady() ? ("nav=" + i("getNavigationState") + " pile=" + i("getHasConnectedPile")) : "n/a";
    }

    private boolean execHead(Cmd c) {
        int angle;
        if ("left".equals(c.dir)) angle = 60;
        else if ("right".equals(c.dir)) angle = 180;
        else if ("nod".equals(c.dir)) angle = 100;
        else if ("shake".equals(c.dir)) angle = 140;
        else angle = 120;                      // center
        if (c.angle >= 0) angle = c.angle;
        boolean ok = serialHead(angle, c.speed);
        if (!ok) {
            try { headClass.getMethod("moveToByAngle", int.class).invoke(head, angle); ok = true; }
            catch (Throwable ignored) { }
        }
        return ok;
    }

    private boolean execWing(Cmd c) {
        if ("wave".equals(c.dir) || "flap".equals(c.dir)) {
            boolean any = false;
            for (int i = 0; i < 2; i++) {
                any |= serialWings(30, 70, 30, 70);
                try { Thread.sleep(320); } catch (InterruptedException ignored) { }
                any |= serialWings(30, 0, 30, 0);
                try { Thread.sleep(320); } catch (InterruptedException ignored) { }
            }
            serialWingsStop();
            return any;
        }
        int angle = "up".equals(c.dir) ? (c.angle >= 0 ? c.angle : 60) : 0;
        boolean ok = serialWings(c.speed, angle, c.speed, angle);
        if (!ok) {
            try {
                if ("up".equals(c.dir)) { wingClass.getMethod("moveUp", int.class).invoke(wing, angle); }
                else { wingClass.getMethod("moveDown", int.class).invoke(wing, angle); }
                ok = true;
            } catch (Throwable ignored) { }
        }
        return ok;
    }

    public void stop() {
        stopHeartbeat();                 // 先掐心跳，否则 261 之后又被心跳拉起来继续走
        serialWheel(W_STOP, 0);          // 串口直发，不依赖 SDK 就绪
        if (!isReady()) return;
        serialHeadStop();
        serialWingsStop();
        try { wheelClass.getMethod("stop").invoke(wheel); } catch (Throwable ignored) { }
        try { headClass.getMethod("stop").invoke(head); } catch (Throwable ignored) { }
        try { wingClass.getMethod("stop", int.class).invoke(wing, 0); } catch (Throwable ignored) { }
    }

    /** 目前左右輪轉速/方向，用於驗證動作是否真的下發到底層。 */
    public String wheelState() {
        if (!isReady()) return "n/a";
        try {
            int l = (Integer) rmClass.getMethod("getLeftWheelSpeed").invoke(mgr);
            int r = (Integer) rmClass.getMethod("getRightWheelSpeed").invoke(mgr);
            int ld = (Integer) rmClass.getMethod("getLeftWheelDirection").invoke(mgr);
            int rd = (Integer) rmClass.getMethod("getRightWheelDirection").invoke(mgr);
            return "L=" + l + "(dir " + ld + ") R=" + r + "(dir " + rd + ")";
        } catch (Throwable t) {
            return "err:" + t.getClass().getSimpleName();
        }
    }

    /** 模型漏輸出 JSON 時的本地兜底：按用戶原話猜動作。 */
    /** 单个中文数字（「两」也是 2，不能靠 indexOf，否则整体错位）。 */
    private static int cnDigit(char ch) {
        switch (ch) {
            case '零': return 0;
            case '一': return 1;
            case '二': case '两': return 2;
            case '三': return 3;
            case '四': return 4;
            case '五': return 5;
            case '六': return 6;
            case '七': return 7;
            case '八': return 8;
            case '九': return 9;
            default: return -1;
        }
    }

    /** 中文数字：一 / 两 / 半 / 十五 / 二十 / 一百二十 → 数值。 */
    private static double cnNum(String t) {
        if (t == null || t.length() == 0) return -1;
        try { return Double.parseDouble(t); } catch (Exception ignored) { }
        if ("半".equals(t)) return 0.5;
        double section = 0, num = 0;
        for (int i = 0; i < t.length(); i++) {
            char ch = t.charAt(i);
            int d = cnDigit(ch);
            if (d >= 0) { num = d; continue; }
            if (ch == '十') { section += (num == 0 ? 1 : num) * 10; num = 0; }
            else if (ch == '百') { section += (num == 0 ? 1 : num) * 100; num = 0; }
            else if (ch == '千') { section += (num == 0 ? 1 : num) * 1000; num = 0; }
            else if (ch == '半') { num += 0.5; }
            else return -1;
        }
        return section + num;
    }

    private static final java.util.regex.Pattern DIST_P = java.util.regex.Pattern.compile(
            "([0-9]+(?:\\.[0-9]+)?|[零一二两三四五六七八九十百千半]+)\\s*(米|m|M|厘米|cm|CM|公分)");
    private static final java.util.regex.Pattern DEG_P = java.util.regex.Pattern.compile(
            "([0-9]{1,3}|[零一二两三四五六七八九十百]+)\\s*(度|°)");

    /** 从话里抠出距离(mm)，没有就 -1。 */
    private static int guessMm(String t) {
        java.util.regex.Matcher m = DIST_P.matcher(t);
        if (!m.find()) return -1;
        double v = cnNum(m.group(1));
        if (v <= 0) return -1;
        String u = m.group(2);
        boolean cm = u.startsWith("厘米") || "cm".equalsIgnoreCase(u) || "公分".equals(u);
        return (int) Math.round(cm ? v * 10 : v * 1000);
    }

    /** 从话里抠出角度(度)，没有就 -1。 */
    private static int guessDeg(String t) {
        java.util.regex.Matcher m = DEG_P.matcher(t);
        if (!m.find()) return -1;
        double v = cnNum(m.group(1));
        return v > 0 ? (int) Math.round(v) : -1;
    }

    public static Cmd guess(String userText) {
        if (userText == null) return null;
        // 繁簡歸一（ASR 常回繁體）
        String t = userText
                .replace("電", "电").replace("樁", "桩").replace("裝", "装")
                .replace("後", "后").replace("轉", "转").replace("頭", "头")
                .replace("揮", "挥").replace("動", "动").replace("開", "开")
                .replace("關", "关").replace("燈", "灯").replace("離", "离")
                .replace("車", "车").replace("個", "个").replace("這", "这");
        Cmd c = new Cmd();
        if (t.contains("挥") || t.contains("招手") || t.contains("动手") || t.contains("打招呼")) {
            c.kind = "wing"; c.dir = "wave"; c.ms = 1200; return c;
        }
        if (t.contains("晚安") || t.contains("关机") || t.contains("睡了") || t.contains("休息吧")
                || t.contains("睡觉")) {
            c.kind = "power"; c.dir = "off"; c.ms = 0; return c;
        }
        if (t.contains("开灯") || t.contains("开个灯") || t.contains("亮一点") || t.contains("把灯打开")) {
            c.kind = "led"; c.dir = "on"; c.angle = 70; c.ms = 0; return c;
        }
        if (t.contains("关灯") || t.contains("把灯关")) {
            c.kind = "led"; c.dir = "off"; c.angle = 0; c.ms = 0; return c;
        }
        if (t.contains("离开充电桩") || t.contains("出桩") || t.contains("下桩") || t.contains("离桩")) {
            c.kind = "nav"; c.dir = "undock"; c.ms = 0; return c;
        }
        if (t.contains("回充") || t.contains("充电桩") || t.contains("回桩") || t.contains("自己充电")) {
            c.kind = "nav"; c.dir = "dock"; c.ms = 0; return c;
        }
        if (t.contains("点头")) { c.kind = "head"; c.dir = "nod"; c.ms = 800; return c; }
        if (t.contains("摇头")) { c.kind = "head"; c.dir = "shake"; c.ms = 800; return c; }
        if (t.contains("转头") || t.contains("看左边") || t.contains("看右边") || t.contains("向左看")) {
            c.kind = "head"; c.dir = t.contains("左") ? "left" : t.contains("右") ? "right" : "center";
            c.ms = 800; return c;
        }
        // —— 走路兜底（模型没吐 JSON 时才走到这里）——
        // 注意顺序：先判「后退」，否则「往后退」里的「往前」之类会误判
        if (t.contains("后退") || t.contains("往后") || t.contains("退后") || t.contains("倒退")) {
            int mm = guessMm(t);
            c.kind = "wheel"; c.dir = "back";
            if (mm > 0) { c.dist = mm; c.ms = 1000; } else { c.ms = 1500; c.speed = 60; }
            return c;
        }
        if (t.contains("前进") || t.contains("往前") || t.contains("向前") || t.contains("往前走")) {
            int mm = guessMm(t);
            c.kind = "wheel"; c.dir = "forward";
            if (mm > 0) { c.dist = mm; c.ms = 1000; } else { c.ms = 1500; c.speed = 60; }
            return c;
        }
        if (t.contains("左转") || t.contains("向左转") || t.contains("往左转")) {
            int deg = guessDeg(t);
            c.kind = "wheel"; c.dir = "left"; c.turn = deg > 0 ? deg : 90; c.ms = 1000;
            return c;
        }
        if (t.contains("右转") || t.contains("向右转") || t.contains("往右转")) {
            int deg = guessDeg(t);
            c.kind = "wheel"; c.dir = "right"; c.turn = deg > 0 ? deg : 90; c.ms = 1000;
            return c;
        }
        return null;
    }

    /**
     * 解析並清理模型回覆：
     *  - 有合法 JSON → 回傳指令，並把 JSON 從文字裡刪掉（不顯示、不朗讀）
     *  - 沒有 JSON → 回傳 null
     * 安全性：speed 夾在 20~200，ms 夾在 300~5000；stop 不需要參數。
     */
    public static Cmd parse(String reply, StringBuilder cleaned) {
        if (reply == null) return null;
        Matcher m = MOVE_JSON.matcher(reply);
        if (!m.find()) {
            if (cleaned != null) cleaned.append(reply);
            return null;
        }
        Cmd c = new Cmd();
        try {
            JSONObject root = new JSONObject(m.group());
            JSONObject obj = root.optJSONObject("move");
            if (obj != null) {
                c.kind = "wheel";
                c.dir = obj.optString("dir", "").trim().toLowerCase();
                c.speed = obj.optInt("speed", 60);
                c.ms = obj.optInt("ms", 1000);
                c.dist = Math.max(0, Math.min(10000, obj.optInt("dist", obj.optInt("distance", 0))));
                c.turn = Math.max(-1, Math.min(360, obj.optInt("turn", obj.optInt("angle", -1))));
                if (!"forward".equals(c.dir) && !"back".equals(c.dir)) c.dist = 0;   // 定距只對前後有意義
                if (!"left".equals(c.dir) && !"right".equals(c.dir)) c.turn = -1;    // 定角只對左右有意義
                if ("shutdown".equals(c.dir) || "poweroff".equals(c.dir)) { c.kind = "power"; c.dir = "off"; }
                else if ("dock".equals(c.dir) || "undock".equals(c.dir)) c.kind = "nav";
                else if (!"forward".equals(c.dir) && !"back".equals(c.dir) && !"left".equals(c.dir)
                        && !"right".equals(c.dir) && !"stop".equals(c.dir)) {
                    if (cleaned != null) cleaned.append(reply);
                    return null;
                }
            } else {
                obj = root.optJSONObject("act");
                if (obj == null) { if (cleaned != null) cleaned.append(reply); return null; }
                String part = obj.optString("part", "head").trim().toLowerCase();
                if ("power".equals(part) || "shutdown".equals(part)) {
                    c.kind = "power";
                    c.dir = "off";
                    obj = null;
                } else if ("dock".equals(part) || "charge".equals(part) || "pile".equals(part)) {
                    c.kind = "nav";
                    c.dir = "dock";
                    obj = null;
                } else if ("led".equals(part) || "light".equals(part)) {
                    c.kind = "led";
                    c.dir = obj.optString("dir", "on").trim().toLowerCase();
                    c.angle = obj.optInt("brightness", obj.optInt("speed", 70));
                    obj = null;
                }
                if ("nav".equals(c.kind) || "led".equals(c.kind) || "power".equals(c.kind)) {
                    // 已處理
                } else {
                c.kind = "wing".equals(part) ? "wing" : "head";
                c.dir = obj.optString("dir", "").trim().toLowerCase();
                c.speed = obj.optInt("speed", "wing".equals(c.kind) ? 30 : 60);
                c.ms = obj.optInt("ms", 800);
                c.angle = obj.has("angle") ? obj.optInt("angle", -1) : -1;
                if ("head".equals(c.kind)) {
                    if (!"left".equals(c.dir) && !"right".equals(c.dir)
                            && !"center".equals(c.dir) && !"nod".equals(c.dir)
                            && !"shake".equals(c.dir)) {
                        if (cleaned != null) cleaned.append(reply);
                        return null;
                    }
                } else if ("wing".equals(c.kind)) {
                    if (!"up".equals(c.dir) && !"down".equals(c.dir)
                            && !"wave".equals(c.dir) && !"flap".equals(c.dir)) {
                        if (cleaned != null) cleaned.append(reply);
                        return null;
                    }
                }
                }
            }
        } catch (Throwable t) {
            if (cleaned != null) cleaned.append(reply);
            return null;
        }
        c.speed = Math.max(20, Math.min(200, c.speed));
        // 轮子允许更长的自动停车窗口：定距走 2~3 米时 5 秒根本不够（1 米 ≈ 5~7 秒）
        int msMax = "wheel".equals(c.kind) ? 12000 : 5000;
        c.ms = Math.max(300, Math.min(msMax, c.ms));
        if (c.angle > 240) c.angle = 240;
        if (c.angle < 0) c.angle = -1;
        if (cleaned != null) {
            String text = m.replaceAll("").replaceAll("\\s{2,}", " ")
                    .replaceAll("[，,、]\\s*$", "").trim();
            cleaned.append(text);
        }
        return c;
    }
}
