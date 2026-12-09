package com.dsh.ai;

import android.app.Activity;
import android.app.PendingIntent;
import android.app.AlertDialog;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.DialogInterface;
import android.content.IntentFilter;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.RectF;
import android.graphics.drawable.GradientDrawable;
import android.media.AudioFormat;
import android.media.AudioRecord;
import android.media.MediaPlayer;
import android.media.MediaRecorder;
import android.location.Location;
import android.location.LocationManager;
import android.os.BatteryManager;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.InputType;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.SurfaceHolder;
import android.view.SurfaceView;
import android.view.View;
import android.view.WindowManager;
import android.view.inputmethod.InputMethodManager;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.DatagramPacket;
import java.net.DatagramSocket;
import java.net.HttpURLConnection;
import java.net.InetAddress;
import java.net.URL;
import java.security.KeyStore;
import java.security.cert.Certificate;
import java.security.cert.CertificateFactory;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.SSLContext;
import javax.net.ssl.TrustManagerFactory;

public class MainActivity extends Activity {

    public static volatile boolean visible = false;

    /** 語音到達前的佔位文案 */
    private static final String PENDING_HINT = "OPC創業中，少話";

    /** 机器人（AI 角色）的名字，台词框的说话人标签用它 */
    private static final String NAME_AI = "小胖";

    private static final String ACTION_PROBE = "com.dsh.ai.PROBE";
    private static final String ACTION_PAT = "com.dsh.ai.PAT";
    private static final String ACTION_SKILL = "com.dsh.ai.SKILL";
    private static final String ACTION_UI = "com.dsh.ai.UI";
    /** 調試/測試：語音喚醒（on / say / file / play） */
    private static final String ACTION_WAKE = "com.dsh.ai.WAKE";

    private static final String ACTION_DEBUG = "com.dsh.ai.DEBUG_TEXT";
    private static final String ACTION_DEBUG_CFG = "com.dsh.ai.DEBUG_CONFIG";

    private static final String ROOT_PEM =
            "-----BEGIN CERTIFICATE-----\n" +
            "MIIDjjCCAnagAwIBAgIQAzrx5qcRqaC7KGSxHQn65TANBgkqhkiG9w0BAQsFADBh\n" +
            "MQswCQYDVQQGEwJVUzEVMBMGA1UEChMMRGlnaUNlcnQgSW5jMRkwFwYDVQQLExB3\n" +
            "d3cuZGlnaWNlcnQuY29tMSAwHgYDVQQDExdEaWdpQ2VydCBHbG9iYWwgUm9vdCBH\n" +
            "MjAeFw0xMzA4MDExMjAwMDBaFw0zODAxMTUyMDAwMDBaMGExCzAJBgNVBAYTAlVT\n" +
            "MRUwEwYDVQQKEwxEaWdpQ2VydCBJbmMxGTAXBgNVBAsTEHd3dy5kaWdpY2VydC5j\n" +
            "b20xIDAeBgNVBAMTF0RpZ2lDZXJ0IEdsb2JhbCBSb290IEcyMIIBIjANBgkqhkiG\n" +
            "9w0BAQEFAAOCAQ8AMIIBCgKCAQEAuzfNNNx7a8myaJCtSnX/RrohCgiN9RlUyfuI\n" +
            "2/Ou8jqJkTx65qsGGmvPrC3oXgkkRLpimn7Wo6h+4FR1IAWsULecYxpsMNzaHxmx\n" +
            "1x7e/dfgy5SDN67sH0NO3Xss0r0upS/kqbitOtSZpLYl6ZtrAGCSYP9PIUkY92eQ\n" +
            "q2EGnI/yuum06ZIya7XzV+hdG82MHauVBJVJ8zUtluNJbd134/tJS7SsVQepj5Wz\n" +
            "tCO7TG1F8PapspUwtP1MVYwnSlcUfIKdzXOS0xZKBgyMUNGPHgm+F6HmIcr9g+UQ\n" +
            "vIOlCsRnKPZzFBQ9RnbDhxSJITRNrw9FDKZJobq7nMWxM4MphQIDAQABo0IwQDAP\n" +
            "BgNVHRMBAf8EBTADAQH/MA4GA1UdDwEB/wQEAwIBhjAdBgNVHQ4EFgQUTiJUIBiV\n" +
            "5uNu5g/6+rkS7QYXjzkwDQYJKoZIhvcNAQELBQADggEBAGBnKJRvDkhj6zHd6mcY\n" +
            "1Yl9PMWLSn/pvtsrF9+wX3N3KjITOYFnQoQj8kVnNeyIv/iPsGEMNKSuIEyExtv4\n" +
            "NeF22d+mQrvHRAiGfzZ0JFrabA0UWTW98kndth/Jsw1HKj2ZL7tcu7XUIOGZX1NG\n" +
            "Fdtom/DzMNU+MeKNhJ7jitralj41E6Vf8PlwUHBHQRFXGU7Aj64GxJUTFy8bJZ91\n" +
            "8rGOmaFvE7FBcf6IKshPECBV1/MUReXgRPTqh5Uykw7+U0b6LJ3/iyK5S9kJRaTe\n" +
            "pLiaWN0bfVKfjllDiIGknibVb63dDcY3fe0Dkhvld1927jyNxF1WW6LZZm6zNTfl\n" +
            "MrY=\n" +
            "-----END CERTIFICATE-----\n";

    private final Handler ui = new Handler(Looper.getMainLooper());
    private final ExecutorService net = Executors.newSingleThreadExecutor();
    private final List<JSONObject> history = new ArrayList<JSONObject>();

    private LinearLayout chatBox;
    private ScrollView chatScroll;
    private EditText inputTxt;
    private TextView status;
    private Button micBtn;
    private Button webBtn;
    private EyeView eyes;
    /** 右上角菜单：输入框 / 语音 / 后端 / 联网 / 设置 全收进下拉面板 */
    private View menuBtn;
    private LinearLayout menuPanel;
    /** 底部台词框：说话人 + 当前这一句 */
    private LinearLayout subtitlePanel;
    private SurfaceView presenceSurface;
    private PresenceWatcher presence;
    private volatile boolean greeting = false;
    private TextView speaker;
    private boolean subtitleIsUser = false;
    /** 云端下发的背景（可爱科技风）；没有就纯黑 */
    private BackgroundView bgView;
    private String bgSyncing = "";
    /** 云端下发的鲸鱼娘立绘（未下发时保持 GONE，退回眼睛模式） */
    private AvatarView avatar;
    private FrameLayout frameRoot;
    /** 最近一次后端下发的表情，形象包就绪时要补上 */
    private String lastFace = "neutral";
    /** 正在下载的形象包 id@ver，防止每轮重复触发 */
    private String avatarSyncing = "";

    private String apiKey = "";
    private String asrUrl = "http://192.168.22.88:8000/v1/audio/transcriptions";
    private String ttsUrl = "http://192.168.22.88:8000/v1/audio/speech";
    private String ttsVoice = "nailong";   // 默认奶龙音色（1.3.15）
    /** 聯網搜索服務位址（內網，純 HTTP） */
    private String searchUrl = WebSearch.DEFAULT_ENDPOINT;
    /** 聯網模式：auto 自動判斷 / on 每句都搜 / off 關閉 */
    private String searchMode = "auto";
    /** Agent 後端（空 = 本地模式；設定後可一鍵連接） */
    private String agentUrl = "";
    /** 城市：機器人沒有 GPS 時給天氣/定位兜底（空 = 後端按公網 IP 猜） */
    private String city = "";
    private volatile boolean agentOn = false;
    /** 後端下發的界面指令（表情/狀態/氣泡/來源） */
    private volatile JSONObject pendingUi = null;
    /** 後端下發的動作（技能走 App 本地執行，不再依賴 adb） */
    private volatile JSONArray pendingActions = null;
    private Button backendBtn;

    /** 動作隊列：一句話拆出來的多條動作按順序執行（走完一段再下一段） */
    private final java.util.ArrayDeque<RobotMove.Cmd> moveQueue = new java.util.ArrayDeque<RobotMove.Cmd>();
    private final ExecutorService motionExec = Executors.newSingleThreadExecutor();
    private volatile boolean motionBusy = false;

    /** 下位機動作（SDK 反射，Agent 用） */
    private final RobotMove robotMove = new RobotMove();
    private volatile RobotMove.Cmd pendingMove = null;


    private volatile boolean muted = false;
    /** 唤醒应答「我在」的预缓存音频：启动/换后端时后台拉好，命中唤醒词直接播。 */
    private volatile File wakeAudio = null;
    private static final String WAKE_TEXT = "我在";
    private final Object wakeLock = new Object();
    private volatile boolean thinking = false;
    /** 头键上升沿：摸到/按下头只触发一次摸头动画 */
    private boolean lastDown = false;
    private long headDownAt = 0;
    /** 按住 220ms 确认是「要说话」再开麦，短按仍然只放摸头动画 */
    private final Runnable headPttStart = new Runnable() {
        public void run() {
            if (!lastDown) return;
            if (pttOn.get()) return;
            if (thinking) { log("HEAD hold ignored: thinking"); return; }
            startPtt();
        }
    };

    /** 語音喚醒（「小胖小胖」） */
    private WakeWord wake;
    private volatile boolean wakeOn = true;
    private volatile String wakePhrase = "小胖小胖";

    private MediaPlayer player;
    /** 本进程启动时刻，崩溃自愈时用来防重启风暴。 */
    private long procStart = 0;

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        getWindow().setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_STATE_HIDDEN);
        procStart = android.os.SystemClock.elapsedRealtime();
        Thread.setDefaultUncaughtExceptionHandler(new Thread.UncaughtExceptionHandler() {
            public void uncaughtException(Thread t, Throwable e) {
                log("CRASH " + t.getName() + ": " + android.util.Log.getStackTraceString(e));
                // 崩了就自己拉回来：AlarmManager 在进程被杀之后依然有效。
                // 开机/启动 20 秒内崩不重启，避免无限重启循环。
                try {
                    long up = android.os.SystemClock.elapsedRealtime() - procStart;
                    if (up > 20000) {
                        Intent i = new Intent(MainActivity.this, MainActivity.class);
                        i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP);
                        PendingIntent pi = PendingIntent.getActivity(MainActivity.this, 7, i,
                                PendingIntent.FLAG_CANCEL_CURRENT);
                        android.app.AlarmManager am =
                                (android.app.AlarmManager) getSystemService(Context.ALARM_SERVICE);
                        am.set(android.app.AlarmManager.RTC, System.currentTimeMillis() + 2500, pi);
                        log("CRASH 2.5s 后自动重启界面");
                    }
                } catch (Throwable ignored) { }
                try { Thread.sleep(400); } catch (InterruptedException ignored) { }
                android.os.Process.killProcess(android.os.Process.myPid());
            }
        });
        loadConfig();
        buildUi();
        BroadcastReceiver dbg = new BroadcastReceiver() {
            @Override public void onReceive(Context c, Intent i) {
                final String t = i.getStringExtra("text");
                log("DEBUG_TEXT recv: " + t);
                if (t != null && t.trim().length() > 0) {
                    ui.post(new Runnable() { public void run() {
                        inputTxt.setText(t.trim());
                        onSend();
                    }});
                }
            }
        };
        BroadcastReceiver skillRx = new BroadcastReceiver() {
            @Override public void onReceive(Context c, Intent i) {
                String json = i.getStringExtra("json");
                if (json == null) json = i.getStringExtra("text");
                if (json != null && json.trim().length() > 0) handleSkill(json.trim());
            }
        };
        registerReceiver(skillRx, new IntentFilter(ACTION_SKILL));
        BroadcastReceiver uiRx = new BroadcastReceiver() {
            @Override public void onReceive(Context c, Intent i) {
                String json = i.getStringExtra("json");
                if (json == null) json = i.getStringExtra("text");
                if (json == null || json.trim().length() == 0) return;
                try {
                    final JSONObject o = new JSONObject(json.trim());
                    log("UI push " + o.toString());
                    applyUi(o);
                } catch (Throwable t) { log("UI push fail " + t); }
            }
        };
        registerReceiver(uiRx, new IntentFilter(ACTION_UI));
        BroadcastReceiver probe = new BroadcastReceiver() {
            @Override public void onReceive(Context c, Intent i) {
                net.execute(new Runnable() { public void run() {
                    try {
                        log("PROBE-BEGIN");
                        log(robotMove.dumpAll());
                        log("PROBE-END");
                    } catch (Throwable t) { log("PROBE fail " + t); }
                }});
            }
        };
        registerReceiver(probe, new IntentFilter(ACTION_PROBE));
        BroadcastReceiver patRx = new BroadcastReceiver() {      // 调试：摸头不用真拍
            @Override public void onReceive(Context c, Intent i) {
                ui.post(new Runnable() { public void run() { onHeadPat(-1); } });
            }
        };
        registerReceiver(patRx, new IntentFilter(ACTION_PAT));
        BroadcastReceiver cfg = new BroadcastReceiver() {
            @Override public void onReceive(Context c, Intent i) {
                SharedPreferences.Editor e = getSharedPreferences("cfg", 0).edit();
                if (i.hasExtra("key")) e.putString("key", i.getStringExtra("key"));
                if (i.hasExtra("asr")) e.putString("asr", i.getStringExtra("asr"));
                if (i.hasExtra("tts")) e.putString("tts", i.getStringExtra("tts"));
                if (i.hasExtra("voice")) e.putString("voice", i.getStringExtra("voice"));
                if (i.hasExtra("search")) e.putString("search", i.getStringExtra("search"));
                if (i.hasExtra("web")) e.putString("web", i.getStringExtra("web"));
                if (i.hasExtra("city")) e.putString("city", i.getStringExtra("city"));
                if (i.hasExtra("agent")) {
                    String ag = i.getStringExtra("agent");
                    e.putString("agent", ag);
                    e.putBoolean("agentOn", ag != null && ag.length() > 0);
                }
                e.commit();
                loadConfig();
                ui.post(new Runnable() { public void run() {
                    updateWebBtn();
                    updateBackendBtn();
                    addNotice("设置已更新");
                }});
                log("config updated search=" + searchUrl + " mode=" + searchMode);
            }
        };
        IntentFilter cf = new IntentFilter(ACTION_DEBUG_CFG);
        registerReceiver(cfg, cf);
        registerReceiver(dbg, new IntentFilter(ACTION_DEBUG));
        RobotMove.setLogger(new RobotMove.Logger() {
            public void log(String s) { MainActivity.this.log(s); }
        });
        log("ROBOT_MOVE init=" + robotMove.init(this));
        log("APP_START");
        startService(new Intent(this, KioskService.class));
        addBubble("嗨～我是小胖。点一下这里就能说话，右上角 ☰ 里有别的。", false);
        setStatus("待机");
        initSdk();
        startHeadPoll();
        // 後端 IP 每天漂：開機先確認舊位址還活著，不行就重新發現；之後每分鐘巡檢一次
        net.execute(new Runnable() { public void run() {
            try {
                boolean had = agentUrl.length() > 0;
                if (had && pingAgent()) return;
                String h = discoverHost();
                if (h == null) return;
                applyDiscovered("http://" + h + ":8002");
                if (!had) {
                    // 全新安裝 / 清過資料：發現到就直接接上，不用再點「後端」
                    agentOn = true;
                    getSharedPreferences("cfg", 0).edit().putBoolean("agentOn", true).commit();
                    ui.post(new Runnable() { public void run() { updateBackendBtn(); } });
                }
            } catch (Throwable t) { log("DISCOVER startup fail " + t); }
        }});
        startBackendGuard();

        BroadcastReceiver wakeRx = new BroadcastReceiver() {
            @Override public void onReceive(Context c, Intent i) {
                if (i.hasExtra("on")) {
                    wakeOn = "true".equals(String.valueOf(i.getStringExtra("on")).toLowerCase())
                            || i.getBooleanExtra("on", false);
                    getSharedPreferences("cfg", 0).edit().putBoolean("wakeOn", wakeOn).commit();
                    log("WAKE debug on=" + wakeOn);
                    startWake();
                }
                String say = i.getStringExtra("say");
                if (say != null) {
                    log("WAKE debug say=" + say);
                    onWake(say.trim());
                }
                String file = i.getStringExtra("file");
                if (file != null && wake != null) {
                    log("WAKE debug file=" + file);
                    wake.testWav(file);
                }
                String play = i.getStringExtra("play");
                if (play != null) {
                    log("WAKE debug play=" + play);
                    playFile(play);
                }
            }
        };
        registerReceiver(wakeRx, new IntentFilter(ACTION_WAKE));
        startWake();
    }

    /* ---------------- config ---------------- */

    private void loadConfig() {
        SharedPreferences sp = getSharedPreferences("cfg", 0);
        apiKey = sp.getString("key", "");
        asrUrl = sp.getString("asr", asrUrl);
        ttsUrl = sp.getString("tts", ttsUrl);
        // 1.3.15：默认音色改成 nailong；老版本存的是 "dania"（旧克隆音默认值）也一并迁移，
        // 用户明确选过别的（auto/zf_xxx/dania.clone…）就不动。
        String v = sp.getString("voice", "");
        if (v == null || v.trim().length() == 0 || "dania".equalsIgnoreCase(v.trim())) {
            v = "nailong";
            sp.edit().putString("voice", v).commit();
        }
        ttsVoice = v;
        searchUrl = sp.getString("search", searchUrl);
        searchMode = sp.getString("web", searchMode);
        agentUrl = sp.getString("agent", agentUrl);
        city = sp.getString("city", "");
        agentOn = sp.getBoolean("agentOn", false) && agentUrl.length() > 0;
        wakeOn = sp.getBoolean("wakeOn", true);
        // 1.3.19：唤醒词改回「小胖小胖」；老版本存的「小胖」自动迁移
        String wp = sp.getString("wakeWord", "");
        if (wp == null || wp.trim().length() == 0 || "小胖".equals(wp.trim())) {
            wp = "小胖小胖";
            sp.edit().putString("wakeWord", wp).commit();
        }
        wakePhrase = wp.trim();
    }

    private void showSettings() {
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(40, 20, 40, 20);

        final EditText eKey = new EditText(this);
        eKey.setHint("DeepSeek API Key (sk-...)");
        eKey.setText(apiKey);
        eKey.setSingleLine(true);
        box.addView(eKey);

        final EditText eAsr = new EditText(this);
        eAsr.setHint("ASR 地址");
        eAsr.setText(asrUrl);
        eAsr.setSingleLine(true);
        box.addView(eAsr);

        final EditText eTts = new EditText(this);
        eTts.setHint("TTS 地址");
        eTts.setText(ttsUrl);
        eTts.setSingleLine(true);
        box.addView(eTts);

        final EditText eVoice = new EditText(this);
        eVoice.setHint("音色：nailong（奶龙）/ auto / zf_xiaoxiao / dania.clone");
        eVoice.setText(ttsVoice);
        eVoice.setSingleLine(true);
        box.addView(eVoice);

        final EditText eSearch = new EditText(this);
        eSearch.setHint("联网搜索服务地址");
        eSearch.setText(searchUrl);
        eSearch.setSingleLine(true);
        eSearch.setInputType(InputType.TYPE_TEXT_VARIATION_URI);
        box.addView(eSearch);

        final EditText eAgent = new EditText(this);
        eAgent.setHint("Agent 后端地址（留空=本地模式）");
        eAgent.setText(agentUrl);
        eAgent.setSingleLine(true);
        eAgent.setInputType(InputType.TYPE_TEXT_VARIATION_URI);
        box.addView(eAgent);

        final CheckBox cWake = new CheckBox(this);
        cWake.setText("语音唤醒（常开麦克风，说唤醒词就能对话）");
        cWake.setTextSize(14);
        cWake.setChecked(wakeOn);
        box.addView(cWake);

        final EditText eWake = new EditText(this);
        eWake.setHint("唤醒词，默认「小胖小胖」");
        eWake.setText(wakePhrase);
        eWake.setSingleLine(true);
        box.addView(eWake);

        final EditText eCity = new EditText(this);
        eCity.setHint("所在城市（天气用，如 上海；留空=按公网 IP 猜）");
        eCity.setText(city);
        eCity.setSingleLine(true);
        box.addView(eCity);

        final TextView hint = new TextView(this);
        hint.setTextSize(13);
        hint.setText("联网模式在底部「联网」按钮切换：自动 / 开 / 关\n"
                + "搜索服务：" + WebSearch.DEFAULT_ENDPOINT + "\n"
                + "启动方式：服务器上 python3 websearch/search_server.py");
        hint.setPadding(8, dp(8), 8, 0);
        box.addView(hint);

        new AlertDialog.Builder(this)
                .setTitle("设置")
                .setView(box)
                .setPositiveButton("保存", new DialogInterface.OnClickListener() {
                    public void onClick(DialogInterface d, int w) {
                        SharedPreferences.Editor e = getSharedPreferences("cfg", 0).edit();
                        e.putString("key", eKey.getText().toString().trim());
                        e.putString("asr", eAsr.getText().toString().trim());
                        e.putString("tts", eTts.getText().toString().trim());
                        e.putString("voice", eVoice.getText().toString().trim());
                        String s = eSearch.getText().toString().trim();
                        e.putString("search", s.length() > 0 ? s : WebSearch.DEFAULT_ENDPOINT);
                        String ag = eAgent.getText().toString().trim();
                        e.putString("agent", ag);
                        if (ag.length() == 0) e.putBoolean("agentOn", false);
                        e.putBoolean("wakeOn", cWake.isChecked());
                        String wp = eWake.getText().toString().trim();
                        e.putString("wakeWord", wp.length() > 0 ? wp : "小胖小胖");
                        e.putString("city", eCity.getText().toString().trim());
                        e.commit();
                        loadConfig();
                        updateWebBtn();
                        startWake();
                        addNotice("设置已保存。");
                    }
                })
                .setNegativeButton("取消", null)
                .setNeutralButton("退出应用", new DialogInterface.OnClickListener() {
                    public void onClick(DialogInterface d, int w) {
                        stopHeadPoll();
                        stopService(new Intent(MainActivity.this, KioskService.class));
                        finish();
                    }
                })
                .show();
    }

    /* ---------------- UI ---------------- */

    /* 视覚小説（VN）布局：
       ┌──────────────────────────────┐
       │ 聆听中…                      │  ← 顶部很轻的状态字（长按进设置）
       │              ☰               │  ← 右上角菜单，输入/语音/后端/联网/设置都收进去
       │          [ 立绘 ]            │
       │ ┌──────────────────────────┐ │
       │ │ 小胖                      │ │  ← 台词框：只显示当前这一句
       │ │ 嗨～我是小胖……            │ │
       │ └──────────────────────────┘ │
       └──────────────────────────────┘ */
    private void buildUi() {
        frameRoot = new FrameLayout(this);
        frameRoot.setBackgroundColor(Color.BLACK);

        // ---- 背景：主机下发的可爱科技风，铺最底层 ----
        bgView = new BackgroundView(this);
        bgView.setVisibility(View.GONE);
        frameRoot.addView(bgView, new FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT));

        // ---- 立绘：居中、比屏幕大一点，底部被台词框压住 ----
        avatar = new AvatarView(this);
        avatar.setVisibility(View.GONE);
        avatar.setCentered(true);
        avatar.setZoom(1.05f);
        avatar.setOffsetY(dp(0));
        frameRoot.addView(avatar, new FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT));

        // 没有形象包时的兜底：两只眼睛，摆在画面中央
        eyes = new EyeView(this);
        FrameLayout.LayoutParams eyeLp = new FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT, dp(150));
        eyeLp.gravity = Gravity.CENTER;
        frameRoot.addView(eyes, eyeLp);

        // ---- 右上角菜单按钮 ----
        menuBtn = new MenuGlyph(this);
        GradientDrawable mbg = new GradientDrawable();
        mbg.setShape(GradientDrawable.OVAL);
        mbg.setColor(0x8C101620);
        menuBtn.setBackgroundDrawable(mbg);
        menuBtn.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) { toggleMenu(); }
        });
        FrameLayout.LayoutParams mbLp = new FrameLayout.LayoutParams(dp(44), dp(44));
        mbLp.gravity = Gravity.TOP | Gravity.END;
        mbLp.topMargin = dp(10);
        mbLp.rightMargin = dp(14);
        frameRoot.addView(menuBtn, mbLp);

        // ---- 右侧下拉菜单：输入框和所有按钮都收在这里 ----
        menuPanel = new LinearLayout(this);
        menuPanel.setOrientation(LinearLayout.VERTICAL);
        GradientDrawable mpg = new GradientDrawable();
        mpg.setColor(0xF21A1F2B);
        mpg.setCornerRadius(dp(14));
        mpg.setStroke(dp(1), 0xFF33405A);
        menuPanel.setBackgroundDrawable(mpg);
        menuPanel.setPadding(dp(14), dp(14), dp(14), dp(12));
        menuPanel.setVisibility(View.GONE);

        inputTxt = new EditText(this);
        inputTxt.setHint("输入文字…");
        inputTxt.setTextColor(Color.WHITE);
        inputTxt.setHintTextColor(Color.GRAY);
        inputTxt.setBackgroundColor(Color.rgb(38, 44, 56));
        inputTxt.setSingleLine(true);
        inputTxt.setTextSize(14);
        LinearLayout row1 = new LinearLayout(this);
        row1.setOrientation(LinearLayout.HORIZONTAL);
        row1.addView(inputTxt, new LinearLayout.LayoutParams(0,
                LinearLayout.LayoutParams.WRAP_CONTENT, 1f));
        Button sendBtn = smallBtn("发送");
        sendBtn.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) { hideKeyboard(); onSend(); }
        });
        row1.addView(sendBtn);
        menuPanel.addView(row1);

        LinearLayout row2 = new LinearLayout(this);
        row2.setOrientation(LinearLayout.HORIZONTAL);
        micBtn = smallBtn("语音");
        micBtn.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) {
                if (pttOn.get()) stopPtt(); else startPtt();
            }
        });
        row2.addView(micBtn, new LinearLayout.LayoutParams(0,
                LinearLayout.LayoutParams.WRAP_CONTENT, 1f));
        backendBtn = smallBtn("后端");
        backendBtn.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) { toggleBackend(); }
        });
        row2.addView(backendBtn, new LinearLayout.LayoutParams(0,
                LinearLayout.LayoutParams.WRAP_CONTENT, 1f));
        webBtn = smallBtn("联网");
        webBtn.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) { cycleSearchMode(); }
        });
        row2.addView(webBtn, new LinearLayout.LayoutParams(0,
                LinearLayout.LayoutParams.WRAP_CONTENT, 1f));
        menuPanel.addView(row2);

        LinearLayout row3 = new LinearLayout(this);
        row3.setOrientation(LinearLayout.HORIZONTAL);
        Button setBtn = smallBtn("设置");
        setBtn.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) { toggleMenu(); showSettings(); }
        });
        row3.addView(setBtn, new LinearLayout.LayoutParams(0,
                LinearLayout.LayoutParams.WRAP_CONTENT, 1f));
        Button exitBtn = smallBtn("退出");
        exitBtn.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) { toggleMenu(); finish(); }
        });
        row3.addView(exitBtn, new LinearLayout.LayoutParams(0,
                LinearLayout.LayoutParams.WRAP_CONTENT, 1f));
        menuPanel.addView(row3);

        FrameLayout.LayoutParams mpLp = new FrameLayout.LayoutParams(dp(238), 
                FrameLayout.LayoutParams.WRAP_CONTENT);
        mpLp.gravity = Gravity.TOP | Gravity.END;
        mpLp.topMargin = dp(62);
        mpLp.rightMargin = dp(14);
        frameRoot.addView(menuPanel, mpLp);

        // ---- 底部台词框 ----
        subtitlePanel = new LinearLayout(this);
        subtitlePanel.setOrientation(LinearLayout.VERTICAL);
        GradientDrawable spg = new GradientDrawable();
        spg.setColor(0xA00A1222);
        spg.setCornerRadius(dp(16));
        spg.setStroke(dp(1), 0x88406A96);
        subtitlePanel.setBackgroundDrawable(spg);
        subtitlePanel.setPadding(dp(20), dp(12), dp(20), dp(20));
        subtitlePanel.setMinimumHeight(dp(92));
        subtitlePanel.setOnClickListener(talkClick);

        // 说话人在左，状态字（聆听中/后端处理中/下载进度）在右，都不挡立绘
        speaker = new TextView(this);
        speaker.setTextSize(13);
        speaker.setTextColor(Color.rgb(127, 208, 255));
        speaker.setTypeface(null, android.graphics.Typeface.BOLD);

        status = new TextView(this);
        status.setTextSize(12);
        status.setTextColor(Color.rgb(122, 134, 153));
        status.setGravity(Gravity.END);
        status.setSingleLine(true);
        status.setPadding(dp(8), 0, 0, 0);

        LinearLayout header = new LinearLayout(this);
        header.setOrientation(LinearLayout.HORIZONTAL);
        header.setGravity(Gravity.BOTTOM);
        header.addView(speaker, new LinearLayout.LayoutParams(0,
                LinearLayout.LayoutParams.WRAP_CONTENT, 1f));
        header.addView(status, new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT));
        LinearLayout.LayoutParams hdrLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        hdrLp.bottomMargin = dp(4);
        header.setOnClickListener(talkClick);
        subtitlePanel.addView(header, hdrLp);

        // 顶部没标题了：长按台词框进设置
        subtitlePanel.setOnLongClickListener(new View.OnLongClickListener() {
            public boolean onLongClick(View v) { showSettings(); return true; }
        });

        chatScroll = new ScrollView(this);
        chatScroll.setVerticalScrollBarEnabled(false);
        chatBox = new LinearLayout(this);
        chatBox.setOrientation(LinearLayout.VERTICAL);
        chatScroll.addView(chatBox);
        // ScrollView 会吃掉单击，所以它自己也得挂 listener，否则点文字没反应
        chatScroll.setOnClickListener(talkClick);
        subtitlePanel.addView(chatScroll, new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, dp(62)));

        FrameLayout.LayoutParams spLp = new FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.WRAP_CONTENT);
        spLp.gravity = Gravity.BOTTOM;
        spLp.setMargins(dp(26), 0, dp(26), dp(2));
        frameRoot.addView(subtitlePanel, spLp);

        setContentView(frameRoot);
        // 有人来了就打招呼：Camera1 需要 surface 才会回调，用 8x8 的小窗
        presenceSurface = new SurfaceView(this);
        frameRoot.addView(presenceSurface, new FrameLayout.LayoutParams(dp(8), dp(8)));
        presenceSurface.getHolder().addCallback(new SurfaceHolder.Callback() {
            public void surfaceCreated(SurfaceHolder holder) { startPresence(); }
            public void surfaceChanged(SurfaceHolder holder, int f, int w, int hh) { }
            public void surfaceDestroyed(SurfaceHolder holder) { stopPresence(); }
        });
        updateWebBtn();
        updateBackendBtn();
        setSpeaker(NAME_AI, false);

        // 已经下载过的形象包 / 背景：开机直接上屏，不必等后端下发
        File cachedBg = AvatarSync.anyCached(this, "background");
        if (cachedBg != null) showBackground(cachedBg);
        File cached = AvatarSync.anyCached(this, "avatar");
        if (cached != null) showAvatar(cached);
    }

    /** 菜单里的小按钮：深色底 + 浅色字，别把系统默认的浅灰按钮糊在脸上。 */
    private Button smallBtn(String text) {
        Button b = new Button(this);
        b.setText(text);
        b.setTextSize(13);
        b.setTextColor(Color.rgb(220, 228, 240));
        GradientDrawable g = new GradientDrawable();
        g.setColor(0xFF2A3242);
        g.setCornerRadius(dp(8));
        b.setBackgroundDrawable(g);
        b.setPadding(dp(6), dp(2), dp(6), dp(2));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        lp.setMargins(dp(4), dp(4), 0, 0);
        b.setLayoutParams(lp);
        return b;
    }

    private void toggleMenu() {
        if (menuPanel == null) return;
        boolean show = menuPanel.getVisibility() != View.VISIBLE;
        menuPanel.setVisibility(show ? View.VISIBLE : View.GONE);
        if (!show) hideKeyboard();
    }

    /* ---------------- Agent 後端 ---------------- */

    private void toggleBackend() {
        if (agentUrl.length() == 0) {
            addNotice("还没有配置后端。右上角 ☰ → 设置 → 填「Agent 后端地址」\n"
                    + "例如 http://192.168.22.88:8002/agent/chat");
            return;
        }
        if (agentOn) {
            agentOn = false;
            getSharedPreferences("cfg", 0).edit().putBoolean("agentOn", false).commit();
            updateBackendBtn();
            addNotice("已断开后端，改用本地模式。");
            return;
        }
        addNotice("正在连接后端…");
        net.execute(new Runnable() { public void run() {
            boolean ok = false;
            try {
                if (agentUrl.length() > 0) ok = pingAgent();
                if (!ok) {
                    log("AGENT ping fail, try UDP discover");
                    String base = discoverBase();
                    if (base != null) {
                        applyDiscovered(base);
                        ok = pingAgent();
                    }
                }
            } catch (Throwable t) { log("AGENT ping fail: " + t); }
            final boolean okF = ok;
            ui.post(new Runnable() { public void run() {
                agentOn = okF;
                getSharedPreferences("cfg", 0).edit().putBoolean("agentOn", okF).commit();
                updateBackendBtn();
                addNotice(okF ? "已连接后端 ✓" : "连不上后端，检查地址或服务是否启动。");
            }});
        }});
    }

    /** 套用後端下發的界面指令：表情 / 狀態 / 氣泡 / 來源。 */
    private void applyUi(final JSONObject json) {
        ui.post(new Runnable() { public void run() {
            try {
                String face = json.optString("face", "");
                if (face.length() > 0) {
                    lastFace = face;
                    if (avatar != null && avatar.getVisibility() == View.VISIBLE) avatar.setFace(face);
                    if (eyes != null && eyes.getVisibility() == View.VISIBLE) eyes.setFace(face);
                    log("UI face=" + face);
                }
                JSONObject av = json.optJSONObject("avatar");
                if (av != null && av.optString("url").length() > 0) applyAvatar(av);
                JSONObject bg = json.optJSONObject("bg");
                if (bg != null && bg.optString("url").length() > 0) applyBackground(bg);
                String status = json.optString("status", "");
                if (status.length() > 0) setStatus(status);
                String accent = json.optString("accent", "");
                if (accent.length() > 0) {
                    try { getWindow().getDecorView().setBackgroundColor(Color.parseColor(accent)); }
                    catch (Throwable ignored) { }
                }
            } catch (Throwable t) { log("UI fail " + t); }
        }});
    }

    /** 云端下发形象包：本地没有这个 id@ver 就下载，下完切到立绘模式。 */
    /** 形象包 url 可能寫死舊 IP：統一改成當前後端主機 + 8010。 */
    private String rewriteAvatarUrl(String url) {
        try {
            String host = hostOf(agentUrl);
            if (host.length() == 0 || url.length() == 0) return url;
            int s = url.indexOf("://");
            if (s < 0) return url;
            int e = url.indexOf('/', s + 3);
            if (e < 0) return url;
            String fixed = "http://" + host + ":8010" + url.substring(e);
            if (!fixed.equals(url)) log("AVATAR url rewrite " + url + " -> " + fixed);
            return fixed;
        } catch (Throwable t) {
            return url;
        }
    }

    private void applyAvatar(final JSONObject av) {
        final String id = av.optString("id", "default");
        final String ver = av.optString("ver", "0");
        final String url = rewriteAvatarUrl(av.optString("url", ""));
        final String sha = av.optString("sha256", "");
        final long size = av.optLong("size", 0);

        if (AvatarSync.ready(this, id, ver)) {
            rememberAvatar(id, ver);
            showAvatar(AvatarSync.dirFor(this, id, ver));
            return;
        }
        final String key = id + "@" + ver;
        if (key.equals(avatarSyncing)) return;
        avatarSyncing = key;
        setStatus("正在下载形象…");
        log("AVATAR download " + key + " " + size + "B <- " + url);
        AvatarSync.ensure(this, id, ver, url, sha, size, new AvatarSync.Callback() {
            public void onProgress(final int pct, final String msg) {
                ui.post(new Runnable() { public void run() { setStatus(msg + " " + pct + "%"); }});
            }
            public void onReady(final File dir) {
                avatarSyncing = "";
                rememberAvatar(id, ver);
                ui.post(new Runnable() { public void run() {
                    showAvatar(dir);
                    setStatus("");
                }});
            }
            public void onFail(final String err) {
                avatarSyncing = "";
                log("AVATAR fail " + key + " " + err);
                ui.post(new Runnable() { public void run() { setStatus("形象下载失败，先用眼睛模式"); }});
            }
        });
    }

    private void rememberAvatar(String id, String ver) {
        getSharedPreferences("cfg", 0).edit()
                .putString("avatarId", id).putString("avatarVer", ver).commit();
    }

    /** 云端下发背景：和形象包同一套下载 / 校验 / 缓存。 */
    private void applyBackground(final JSONObject bg) {
        final String id = bg.optString("id", "bg");
        final String ver = bg.optString("ver", "0");
        final String url = rewriteAvatarUrl(bg.optString("url", ""));
        final String sha = bg.optString("sha256", "");
        final long size = bg.optLong("size", 0);

        if (AvatarSync.ready(this, id, ver)) {
            showBackground(AvatarSync.dirFor(this, id, ver));
            return;
        }
        final String key = id + "@" + ver;
        if (key.equals(bgSyncing)) return;
        bgSyncing = key;
        log("BG download " + key + " " + size + "B <- " + url);
        AvatarSync.ensure(this, id, ver, url, sha, size, new AvatarSync.Callback() {
            public void onProgress(int pct, String msg) { }
            public void onReady(final File dir) {
                bgSyncing = "";
                ui.post(new Runnable() { public void run() { showBackground(dir); }});
            }
            public void onFail(String err) {
                bgSyncing = "";
                log("BG fail " + key + " " + err);
            }
        });
    }

    private void showBackground(final File dir) {
        ui.post(new Runnable() { public void run() {
            if (bgView == null) return;
            bgView.setPack(dir);
            if (bgView.hasPack()) {
                bgView.setVisibility(View.VISIBLE);
                log("BG ready " + dir.getAbsolutePath());
            } else {
                log("BG bad pack " + dir.getAbsolutePath());
            }
        }});
    }

    /** 形象包就位：立绘上屏，眼睛模式收起。 */
    private void showAvatar(final File dir) {
        ui.post(new Runnable() { public void run() {
            if (avatar == null) return;
            avatar.setPack(dir);
            if (avatar.hasPack()) {
                avatar.setVisibility(View.VISIBLE);
                if (eyes != null) eyes.setVisibility(View.GONE);
                avatar.setFace(lastFace);
                log("AVATAR ready " + dir.getAbsolutePath() + " face=" + lastFace);
            } else {
                log("AVATAR bad pack " + dir.getAbsolutePath());
            }
        }});
    }

    private void updateBackendBtn() {
        ui.post(new Runnable() { public void run() {
            if (backendBtn == null) return;
            backendBtn.setText(agentOn ? "后端✓" : "后端");
            backendBtn.setTextColor(agentOn ? Color.rgb(60, 200, 120) : Color.GRAY);
        }});
    }

    /* ---------------- 後端位址自動發現 ----------------
       WSL 的 IP 走 DHCP 每天漂，App 裡寫死一定過幾天就失效。三級探測：
         1) 上次成功的 host（存 prefs）→ 直接打 /health
         2) UDP 廣播 XIAOPANG-DISCOVER:8004，後端用「收到包的那張網卡位址」回話
         3) 兜底：掃自己所在網段的 8002，用 /health 裡的 service 欄位認人
       找到就把 agent / asr / tts 一起換掉並存檔，全在後台線程跑。 */

    private String discoverHost() {
        String cached = getSharedPreferences("cfg", 0).getString("host", "");
        if (cached.length() > 0 && pingHost(cached)) {
            log("DISCOVER cached " + cached);
            return cached;
        }
        String h = discoverByBroadcast();
        if (h == null) h = discoverByScan();
        return h;
    }

    /** 只認帶 xiaopang-agent 標記的 /health，免得把網段裡別的 8002 當成後端。 */
    private boolean pingHost(String host) {
        try {
            String resp = httpGet("http://" + host + ":8002/health", 2500);
            return resp != null && resp.contains("xiaopang-agent");
        } catch (Throwable t) {
            return false;
        }
    }

    private String discoverByBroadcast() {
        DatagramSocket s = null;
        try {
            s = new DatagramSocket();
            s.setBroadcast(true);
            s.setSoTimeout(400);
            byte[] msg = "XIAOPANG-DISCOVER".getBytes("UTF-8");
            List<InetAddress> targets = new ArrayList<InetAddress>();
            targets.add(InetAddress.getByName("255.255.255.255"));
            try {
                for (java.net.NetworkInterface ni : java.util.Collections.list(
                        java.net.NetworkInterface.getNetworkInterfaces())) {
                    if (!ni.isUp() || ni.isLoopback()) continue;
                    for (java.net.InterfaceAddress ia : ni.getInterfaceAddresses()) {
                        if (!(ia.getAddress() instanceof java.net.Inet4Address)) continue;
                        InetAddress bc = ia.getBroadcast();
                        if (bc != null) targets.add(bc);
                    }
                }
            } catch (Throwable ignore) { }
            for (int round = 0; round < 4; round++) {
                for (InetAddress t : targets) {
                    try { s.send(new DatagramPacket(msg, msg.length, t, 8004)); } catch (Throwable ignore) { }
                }
                long until = System.currentTimeMillis() + 400;
                while (System.currentTimeMillis() < until) {
                    try {
                        byte[] buf = new byte[512];
                        DatagramPacket p = new DatagramPacket(buf, buf.length);
                        s.receive(p);
                        String resp = new String(p.getData(), 0, p.getLength(), "UTF-8");
                        JSONObject o = new JSONObject(resp);
                        String ip = o.optString("ip", p.getAddress().getHostAddress());
                        log("DISCOVER udp " + resp);
                        if (ip.length() > 0 && pingHost(ip)) return ip;
                    } catch (java.net.SocketTimeoutException te) {
                        break;
                    }
                }
            }
        } catch (Throwable t) {
            log("DISCOVER bcast fail " + t);
        } finally {
            if (s != null) s.close();
        }
        return null;
    }

    private static String ipOf(int v) {
        return ((v >>> 24) & 0xff) + "." + ((v >>> 16) & 0xff) + "." + ((v >>> 8) & 0xff) + "." + (v & 0xff);
    }

    private static int intOf(byte[] a) {
        return ((a[0] & 0xff) << 24) | ((a[1] & 0xff) << 16) | ((a[2] & 0xff) << 8) | (a[3] & 0xff);
    }

    /** 本機所在網段的主機位址（/22 以內的網段才掃，避免掃爆）。 */
    private List<String> subnetHosts() {
        List<String> out = new ArrayList<String>();
        try {
            for (java.net.NetworkInterface ni : java.util.Collections.list(
                    java.net.NetworkInterface.getNetworkInterfaces())) {
                if (!ni.isUp() || ni.isLoopback()) continue;
                for (java.net.InterfaceAddress ia : ni.getInterfaceAddresses()) {
                    if (!(ia.getAddress() instanceof java.net.Inet4Address)) continue;
                    int prefix = ia.getNetworkPrefixLength();
                    if (prefix < 22) continue;
                    int ip = intOf(ia.getAddress().getAddress());
                    int mask = prefix == 0 ? 0 : (0xffffffff << (32 - prefix));
                    int net = ip & mask;
                    int bc = ip | ~mask;
                    for (int x = net + 1; x < bc && out.size() < 1024; x++) out.add(ipOf(x));
                }
            }
        } catch (Throwable ignore) { }
        return out;
    }

    private String discoverByScan() {
        List<String> hosts = subnetHosts();
        if (hosts.isEmpty()) return null;
        log("DISCOVER scan " + hosts.size() + " hosts");
        ExecutorService pool = Executors.newFixedThreadPool(64);
        final java.util.concurrent.atomic.AtomicReference<String> found =
                new java.util.concurrent.atomic.AtomicReference<String>();
        for (final String ip : hosts) {
            pool.execute(new Runnable() { public void run() {
                if (found.get() != null) return;
                try {
                    java.net.Socket sk = new java.net.Socket();
                    sk.connect(new java.net.InetSocketAddress(ip, 8002), 350);
                    sk.close();
                    if (pingHost(ip)) {
                        found.compareAndSet(null, ip);
                        log("DISCOVER scan hit " + ip);
                    }
                } catch (Throwable ignore) { }
            }});
        }
        pool.shutdown();
        try { pool.awaitTermination(20, java.util.concurrent.TimeUnit.SECONDS); } catch (Throwable ignore) { }
        return found.get();
    }

    private String discoverBase() {
        String host = discoverHost();
        return host == null ? null : "http://" + host + ":8002";
    }

    private String hostOf(String url) {
        try {
            int s = url.indexOf("://");
            s = s >= 0 ? s + 3 : 0;
            int e = url.indexOf('/', s);
            String hp = e > 0 ? url.substring(s, e) : url.substring(s);
            int c = hp.indexOf(':');
            return c > 0 ? hp.substring(0, c) : hp;
        } catch (Throwable t) {
            return "";
        }
    }

    private boolean portOpen(String host, int port) {
        try {
            java.net.Socket sk = new java.net.Socket();
            sk.connect(new java.net.InetSocketAddress(host, port), 800);
            sk.close();
            return true;
        } catch (Throwable t) {
            return false;
        }
    }

    /** 用發現到的後端位址更新 agent/asr/tts 並存檔（IP 變了全自動跟上）。 */
    private void applyDiscovered(String base) {
        try {
            String host = hostOf(base);
            if (host.length() == 0) return;
            agentUrl = "http://" + host + ":8002/agent/chat";
            asrUrl = "http://" + host + ":8000/v1/audio/transcriptions";
            ttsUrl = "http://" + host + ":8000/v1/audio/speech";
            if (presence != null) presence.setUrl(presenceUrl());
            getSharedPreferences("cfg", 0).edit()
                    .putString("host", host)
                    .putString("agent", agentUrl)
                    .putString("asr", asrUrl)
                    .putString("tts", ttsUrl).commit();
            // 8001 在 WSL 上只綁 127.0.0.1（搜索由 agent 端做），連得上才改
            if (portOpen(host, 8001)) {
                searchUrl = "http://" + host + ":8001/v1/search";
                getSharedPreferences("cfg", 0).edit().putString("search", searchUrl).commit();
            }
            log("DISCOVER applied host=" + host + " agent=" + agentUrl);
            prefetchWakeVoice();
        } catch (Throwable t) {
            log("DISCOVER apply fail " + t);
        }
    }

    private volatile boolean guardRunning = true;
    private Thread guardThread;

    /** 後台巡檢：後端 IP 漂了之後 1~2 分鐘內自己切過去，不用重啟 App。 */
    private void startBackendGuard() {
        if (guardThread != null) return;
        guardThread = new Thread(new Runnable() { public void run() {
            int bad = 0;
            while (guardRunning) {
                try { Thread.sleep(60000); } catch (InterruptedException e) { return; }
                try {
                    if (!agentOn || agentUrl.length() == 0) { bad = 0; continue; }
                    if (pingAgent()) { bad = 0; continue; }
                    bad++;
                    log("GUARD agent unreachable " + bad);
                    if (bad >= 2) {
                        bad = 0;
                        String h = discoverHost();
                        if (h != null) {
                            applyDiscovered("http://" + h + ":8002");
                            log("GUARD switched to " + h + " ok=" + pingAgent());
                        } else {
                            log("GUARD discover failed");
                        }
                    }
                } catch (Throwable t) { log("GUARD err " + t); }
            }
        }});
        guardThread.setDaemon(true);
        guardThread.start();
    }

    private String agentBase() {
        String u = agentUrl;
        int i = u.indexOf("/agent/");
        return i > 0 ? u.substring(0, i) : u;
    }

    private boolean pingAgent() {
        try {
            String resp = httpGet(agentBase() + "/health", 4000);
            return resp != null && resp.contains("\"ok\"");
        } catch (Throwable t) {
            return false;
        }
    }

    private String httpGet(String url, int timeoutMs) throws Exception {
        HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
        c.setConnectTimeout(4000);
        c.setReadTimeout(timeoutMs);
        int code = c.getResponseCode();
        String r = readAll(code >= 200 && code < 300 ? c.getInputStream() : c.getErrorStream());
        if (code < 200 || code >= 300) throw new RuntimeException("HTTP " + code);
        return r;
    }

    private String httpPost(String url, String body, int timeoutMs) throws Exception {
        HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
        c.setRequestMethod("POST");
        c.setConnectTimeout(4000);
        c.setReadTimeout(timeoutMs);
        c.setDoOutput(true);
        c.setRequestProperty("Content-Type", "application/json; charset=utf-8");
        OutputStream os = c.getOutputStream();
        os.write(body.getBytes("UTF-8"));
        os.flush();
        os.close();
        int code = c.getResponseCode();
        String r = readAll(code >= 200 && code < 300 ? c.getInputStream() : c.getErrorStream());
        if (code < 200 || code >= 300) throw new RuntimeException("HTTP " + code + " " + r);
        return r;
    }

    /** 送到 Agent 後端，取回回覆（技能由後端執行）。 */
    private String agentChat(String text) throws Exception {
        try {
            return agentChatOnce(text);
        } catch (Exception e) {
            log("AGENT chat fail, try discover: " + e);
            String base = discoverBase();
            if (base == null) throw e;
            applyDiscovered(base);
            return agentChatOnce(text);
        }
    }

    /** 上報給後端的本機狀態：時間 / 電量 / 位置 / 城市。
     *  agent 的 get_time / get_battery / get_location / get_weather 都讀這一份。 */
    private JSONObject deviceJson() {
        JSONObject d = new JSONObject();
        try {
            d.put("time", new java.text.SimpleDateFormat("yyyy-MM-dd HH:mm:ss",
                    java.util.Locale.US).format(new java.util.Date()));
            d.put("tz", java.util.TimeZone.getDefault().getID());
            d.put("epoch", System.currentTimeMillis() / 1000);
            d.put("uptime_s", android.os.SystemClock.elapsedRealtime() / 1000);
        } catch (Throwable t) { }
        // 電量：以**下位機 MCU** 為準。Android 那個 /sys/class/power_supply/battery 是空殼
        // （present=0、voltage_now=0、capacity 恆為 100），拿它上報必然永遠「滿電」。
        try {
            int lvl = robotMove.batteryLevel();
            int mv = robotMove.batteryVoltage();
            int st = robotMove.batteryState();
            if (lvl >= 0) { d.put("battery", lvl); d.put("battery_src", "mcu"); }
            if (mv > 0) d.put("battery_mv", mv);
            if (st >= 0) { d.put("battery_state", st); d.put("charging", st != 0); }
            int er = robotMove.electricRaw();
            if (er > 0) d.put("battery_raw", er);
        } catch (Throwable t) { log("DEVICE mcu fail " + t); }
        // SDK 沒就緒才退回 Android 的 sticky intent / sysfs（僅作兜底）
        try {
            if (d.opt("battery") == null) {
                Intent bi = registerReceiver(null, new IntentFilter(Intent.ACTION_BATTERY_CHANGED));
                if (bi != null) {
                    int level = bi.getIntExtra(BatteryManager.EXTRA_LEVEL, -1);
                    int scale = bi.getIntExtra(BatteryManager.EXTRA_SCALE, 100);
                    if (level >= 0 && scale > 0) {
                        d.put("battery", level * 100 / scale);
                        d.put("battery_src", "android");
                    }
                }
            }
        } catch (Throwable t) { }
        try {
            if (d.opt("battery") == null) {
                String cap = catFile("/sys/class/power_supply/battery/capacity");
                if (cap.length() > 0) {
                    d.put("battery", Integer.parseInt(cap.trim()));
                    d.put("battery_src", "sysfs-stub");
                }
            }
            String tp = catFile("/sys/class/power_supply/battery/temp");
            if (tp.length() > 0) d.put("battery_temp", Math.round(Integer.parseInt(tp.trim()) / 10.0));
        } catch (Throwable t) { log("DEVICE sysfs fail " + t); }
        try {
            Location loc = lastKnownLocation();
            if (loc != null) {
                d.put("lat", loc.getLatitude());
                d.put("lon", loc.getLongitude());
                d.put("acc", Math.round(loc.getAccuracy()));
                d.put("loc_src", loc.getProvider());
            }
        } catch (Throwable t) { }
        try { if (city != null && city.length() > 0) d.put("city", city); } catch (Throwable t) { }
        return d;
    }

    /** 取所有已啟用 provider 裡最近的一次定位（這台沒 GPS，通常是 null）。 */
    private Location lastKnownLocation() {
        try {
            LocationManager lm = (LocationManager) getSystemService(LOCATION_SERVICE);
            if (lm == null) return null;
            Location best = null;
            for (String p : lm.getProviders(true)) {
                Location l = null;
                try { l = lm.getLastKnownLocation(p); } catch (Throwable ignore) { }
                if (l == null) continue;
                if (best == null || l.getTime() > best.getTime()) best = l;
            }
            return best;
        } catch (Throwable t) {
            return null;
        }
    }

    /** 讀 /sys 裡的一行（電量、狀態、溫度），讀不到返回空串。 */
    private static String catFile(String path) {
        java.io.BufferedReader r = null;
        try {
            r = new java.io.BufferedReader(new java.io.FileReader(path));
            String line = r.readLine();
            return line == null ? "" : line.trim();
        } catch (Throwable t) {
            return "";
        } finally {
            try { if (r != null) r.close(); } catch (Throwable ignore) { }
        }
    }

    private String agentChatOnce(String text) throws Exception {
        JSONObject body = new JSONObject();
        body.put("session", "robot1");
        body.put("text", text);
        try { body.put("device", deviceJson()); } catch (Throwable t) { log("DEVICE json fail " + t); }
        String resp = httpPost(agentUrl, body.toString(), 45000);
        JSONObject o = new JSONObject(resp);
        pendingActions = o.optJSONArray("actions");
        if (pendingActions != null) {
            for (int i = 0; i < pendingActions.length(); i++) {
                JSONObject a = pendingActions.optJSONObject(i);
                if (a != null) log("AGENT action " + a.optString("skill") + " ok=" + a.optBoolean("ok"));
            }
        }
        pendingUi = o.optJSONObject("ui");
        if (pendingUi != null) log("AGENT ui " + pendingUi.toString());
        String r = o.optString("reply", "");
        log("AGENT reply " + r);
        return r;
    }

    /* ---------------- 聯網開關 ---------------- */

    private void cycleSearchMode() {
        if ("auto".equals(searchMode)) searchMode = "on";
        else if ("on".equals(searchMode)) searchMode = "off";
        else searchMode = "auto";
        getSharedPreferences("cfg", 0).edit().putString("web", searchMode).commit();
        updateWebBtn();
        String msg = "auto".equals(searchMode) ? "联网：自动（需要时搜索）"
                : ("on".equals(searchMode) ? "联网：开（每句都先搜）" : "联网：关（只用模型知识）");
        addNotice(msg);
        log("searchMode=" + searchMode);
    }

    private void updateWebBtn() {
        final String mode = searchMode;
        ui.post(new Runnable() { public void run() {
            if (webBtn == null) return;
            if ("auto".equals(mode)) {
                webBtn.setText("联网·自动");
                webBtn.setTextColor(Color.rgb(90, 160, 255));
            } else if ("on".equals(mode)) {
                webBtn.setText("联网·开");
                webBtn.setTextColor(Color.rgb(60, 200, 120));
            } else {
                webBtn.setText("联网·关");
                webBtn.setTextColor(Color.GRAY);
            }
        }});
    }

    private int dp(int v) {
        return (int) TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v,
                getResources().getDisplayMetrics());
    }

    /** 台词框说一句（视觉小说式：一屏只留当前这句，不堆历史）。 */
    private void addBubble(String text, boolean user) {
        addBubble(text, user, null);
    }

    /** 台词：來源以更小更灰的字接在後面。 */
    private void addBubble(String text, boolean user, String sources) {
        TextView t = addBubbleView(user);
        t.setText(answerSpan(text, sources));
    }

    /** 系统提示（连上后端、切联网模式这类），用灰色小字，不占用「谁在说话」。 */
    private void addNotice(String text) {
        ui.post(new Runnable() { public void run() {
            chatBox.removeAllViews();
            setSpeaker("", false);
            TextView t = subtitleTextView(false);
            t.setText(text);
            t.setTextSize(14);
            t.setTextColor(Color.rgb(160, 170, 185));
            chatBox.addView(t);
            scrollToBottom();
        }});
    }

    /** 换说话人：user=true 是「我」，否则是机器人名字。 */
    private void setSpeaker(final String name, final boolean user) {
        ui.post(new Runnable() { public void run() {
            if (speaker == null) return;
            speaker.setText(name == null ? "" : name);
            speaker.setTextColor(user ? Color.rgb(170, 210, 255) : Color.rgb(127, 208, 255));
            speaker.setVisibility(name == null || name.length() == 0 ? View.GONE : View.VISIBLE);
        }});
    }

    /** 建一句空台词并回传，供「先佔位、再逐字吐答案」使用。 */
    private TextView addBubbleView(boolean user) {
        LineView t = new LineView(user);
        if (user) t.attachNow();          // 用户这句立刻上屏
        return t;
    }

    /** 台词行：真正有字了才挂进台词框，免得「思考中」的占位把用户刚说的话顶掉。 */
    private class LineView extends TextView {
        private final boolean user;
        private boolean attached = false;

        LineView(boolean user) {
            super(MainActivity.this);
            this.user = user;
            setTextSize(19);
            setTextColor(user ? Color.rgb(190, 220, 255) : Color.rgb(242, 246, 252));
            setLineSpacing(dp(3), 1f);
            setMaxLines(3);
            setEllipsize(android.text.TextUtils.TruncateAt.END);
            setOnClickListener(talkClick);
        }

        void attachNow() {
            if (attached || chatBox == null) return;
            chatBox.removeAllViews();
            chatBox.addView(this);
            attached = true;
            setSpeaker(user ? "我" : NAME_AI, user);
            scrollToBottom();
        }

        @Override public void setText(CharSequence text, BufferType type) {
            if (text != null && text.length() > 0) attachNow();
            super.setText(text, type);
        }
    }

    private TextView subtitleTextView(boolean user) {
        TextView t = new TextView(this);
        t.setTextSize(19);
        t.setTextColor(user ? Color.rgb(190, 220, 255) : Color.rgb(242, 246, 252));
        t.setLineSpacing(dp(3), 1f);
        t.setMaxLines(3);
        t.setEllipsize(android.text.TextUtils.TruncateAt.END);
        return t;
    }

    private static android.text.SpannableString answerSpan(String text, String sources) {
        if (sources == null || sources.length() == 0) {
            return new android.text.SpannableString(text);
        }
        String body = text + "\n來源：" + sources;
        android.text.SpannableString ss = new android.text.SpannableString(body);
        int s = text.length();
        ss.setSpan(new android.text.style.RelativeSizeSpan(0.72f), s, body.length(),
                android.text.Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        ss.setSpan(new android.text.style.ForegroundColorSpan(Color.rgb(150, 150, 150)),
                s, body.length(), android.text.Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        return ss;
    }

    private void scrollToBottom() {
        ui.post(new Runnable() { public void run() { chatScroll.fullScroll(View.FOCUS_DOWN); } });
    }

    /** 佔位氣泡：語音還沒到之前顯示這行。 */
    private void setPendingBubble(final TextView tv, final String hint) {
        ui.post(new Runnable() { public void run() {
            tv.setText(hint);
            tv.setTextColor(Color.rgb(150, 150, 150));
            tv.setTypeface(null, android.graphics.Typeface.ITALIC);
        }});
    }

    /** 像主流 AI 一樣逐字吐出答案；吐完再補上灰色來源。 */
    private void typeWrite(final TextView tv, final String text, final String sources) {
        ui.post(new Runnable() { public void run() { tv.setTypeface(null, android.graphics.Typeface.NORMAL); }});
        final int step = 2;                 // 每 45ms 吐 2 個字
        final int[] i = {0};
        final Runnable[] tick = new Runnable[1];
        tick[0] = new Runnable() { public void run() {
            i[0] = Math.min(text.length(), i[0] + step);
            if (i[0] >= text.length()) {
                tv.setText(answerSpan(text, sources));
            } else {
                tv.setText(text.substring(0, i[0]));
            }
            chatScroll.fullScroll(View.FOCUS_DOWN);
            if (i[0] < text.length()) ui.postDelayed(tick[0], 45);
        }};
        ui.post(tick[0]);
    }

    private void setStatus(final String s) {
        ui.post(new Runnable() { public void run() {
            status.setText(s);
            if (eyes != null) eyes.setBusy(pttOn.get() || thinking);
            if (micBtn != null) micBtn.setText(pttOn.get() ? "停止" : "语音");
        }});
    }

    /* ---------------- push to talk ---------------- */

    /* ---------------- SDK: head key (push-to-talk) ---------------- */

    private Object mgr;
    private Class<?> rmClass;
    private int lastHead = -99999;
    private final java.util.concurrent.atomic.AtomicBoolean pttOn =
            new java.util.concurrent.atomic.AtomicBoolean(false);

    private void initSdk() {
        try {
            dalvik.system.DexClassLoader cl = new dalvik.system.DexClassLoader(
                    "/system/app/robot-test-sdk.apk",
                    getDir("dex", 0).getAbsolutePath(), null, getClassLoader());
            rmClass = cl.loadClass("com.efrobot.library.RobotManager");
            mgr = rmClass.getMethod("getInstance", Context.class).invoke(null, this);
            log("SDK OK");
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
        } catch (Throwable t) { log("SDK fail: " + t); }
    }

    /* ---------------- 語音喚醒「小胖小胖」 ---------------- */

    /** 建立 / 重啟喚醒監聽（改設置或廣播切換時調用）。 */
    private void startWake() {
        if (wake != null) {
            wake.stop();
            wake = null;
        }
        if (!wakeOn) {
            log("WAKE off");
            return;
        }
        wake = new WakeWord(wakePhrase,
                new WakeWord.Transcriber() {
                    public String transcribe(byte[] pcm) throws Exception { return asr(pcm); }
                },
                new WakeWord.Busy() {
                    public boolean busyNow() {
                        return pttOn.get() || thinking || muted || !visible;
                    }
                },
                new WakeWord.Listener() {
                    public void onWake(String tail) { MainActivity.this.onWake(tail); }
                    public void onCommand(byte[] pcm) {
                        log("WAKE command -> submit " + pcm.length + "B");
                        submit(pcm);
                    }
                    public void onLog(String s) { MainActivity.this.log(s); }
                });
        wake.start();
        prefetchWakeVoice();
        log("WAKE on phrase='" + wakePhrase + "' asr=" + asrUrl);
    }

    /** 命中喚醒詞：先應一聲「我在」（播预缓存音频，播完自动听命令）。 */
    private void onWake(final String tail) {
        log("WAKE trigger tail='" + tail + "'");
        setStatus("我在");
        ui.post(new Runnable() { public void run() {
            addBubble("我在", false);
        }});
        if (tail != null && tail.length() > 0) {
            // 「小胖，往前走」一句說完：直接把後半句當命令
            ui.post(new Runnable() { public void run() { addBubble(tail, true); }});
            thinking = true;
            net.execute(new Runnable() { public void run() { turnBody(tail); } });
            return;
        }
        speakWakeReply();
        ui.postDelayed(new Runnable() { public void run() {
            if (!thinking && !pttOn.get() && !muted) setStatus("我在，请说…");
        }}, 700);
    }

    /* ---------------- 唤醒应答「我在」 ---------------- */

    private static String readSmall(File f) {
        try {
            java.io.FileInputStream in = new java.io.FileInputStream(f);
            byte[] b = new byte[(int) Math.min(f.length(), 4096)];
            int n = in.read(b);
            in.close();
            return n > 0 ? new String(b, 0, n, "UTF-8").trim() : "";
        } catch (Throwable t) {
            return "";
        }
    }

    private static void writeSmall(File f, String s) {
        try {
            java.io.OutputStreamWriter w =
                    new java.io.OutputStreamWriter(new java.io.FileOutputStream(f), "UTF-8");
            w.write(s);
            w.close();
        } catch (Throwable ignored) { }
    }

    private String wakeSig() {
        return ttsUrl + "|" + ttsVoice + "|" + WAKE_TEXT;
    }

    /** 后台把「我在」合成好存本地，唤醒时零延迟播放。 */
    private void prefetchWakeVoice() {
        final String sig = wakeSig();
        new Thread(new Runnable() { public void run() {
            synchronized (wakeLock) {
            try {
                File meta = new File(getCacheDir(), "wake_reply.sig");
                File cur = new File(getCacheDir(), "wake_reply.mp3");
                if (!cur.exists()) cur = new File(getCacheDir(), "wake_reply.wav");
                if (cur.exists() && cur.length() > 1000 && sig.equals(readSmall(meta))) {
                    wakeAudio = cur;
                    log("WAKE voice ready (cached) " + cur.length() + "B");
                    return;
                }
                File f = ttsTo(WAKE_TEXT, "wake_reply");
                if (f == null || f.length() < 1000) {
                    log("WAKE voice prefetch empty");
                    return;
                }
                writeSmall(meta, sig);
                wakeAudio = f;
                log("WAKE voice cached " + f.length() + "B");
            } catch (Throwable t) {
                log("WAKE voice prefetch fail " + t);
            }
            }
        }}, "wake-voice").start();
    }

    /** 播「我在」，播完把麦克风切回「直接听命令」状态。 */
    private void speakWakeReply() {
        muted = true;                       // 播的时候把唤醒麦克风让出来，避免自己听自己
        new Thread(new Runnable() { public void run() {
            File f = wakeAudio;
            if (f == null || !f.exists()) {
                synchronized (wakeLock) {
                    try {
                        f = ttsTo(WAKE_TEXT, "wake_reply");
                        if (f != null && f.length() > 1000) {
                            writeSmall(new File(getCacheDir(), "wake_reply.sig"), wakeSig());
                            wakeAudio = f;
                        }
                    } catch (Throwable t) {
                        log("WAKE voice fetch fail " + t);
                    }
                }
            }
            if (f != null && f.exists()) {
                setStatus("说话中…");
                playSync(f);
            } else {
                log("WAKE 无语音可播");
            }
            ui.postDelayed(new Runnable() { public void run() {
                muted = false;
                setStatus("我在，请说…");
                if (wake != null) wake.listenCommand();   // 不用再说唤醒词，下一句就是命令
            }}, 200);
        }}, "wake-reply").start();
    }

    /** 調試用：在機器人上放一段 wav（測「喇叭→麥克風」回授路徑）。 */
    private void playFile(final String path) {
        new Thread(new Runnable() { public void run() {
            MediaPlayer mp = new MediaPlayer();
            try {
                mp.setDataSource(path);
                mp.prepare();
                mp.start();
                Thread.sleep(5000);
            } catch (Throwable t) {
                log("PLAY fail " + t);
            } finally {
                try { mp.release(); } catch (Throwable ignored) { }
            }
        }}).start();
    }

    private volatile boolean headPolling = false;
    private Thread headThread;

    private void startHeadPoll() {
        if (headPolling && headThread != null && headThread.isAlive()) return;
        headPolling = true;
        headThread = new Thread(new Runnable() { public void run() {
            final Thread self = Thread.currentThread();
            // 旧线程在 onPause/onResume 切换后可能还没退出，用身份判断让它自然结束，
            // 否则会出现两条轮询线程（日志里每条状态都打两遍）
            while (headPolling && headThread == self) {
                try {
                    if (mgr != null) {
                        final int k = (Integer) rmClass.getMethod("getHeadKeyState").invoke(mgr);
                        if (k != lastHead) { log("HEAD " + lastHead + " -> " + k); lastHead = k; }
                        // RobotState.HEADKEY_STATE_UP=0 / AWAKEN=1 / STOP=2（-10000=无效）
                        // 实机上同一个「按头」有时报 1（摸头）有时报 2，单纯按 2 判开麦会漏。
                        // 现在：**按住 ≥220ms 一律开麦**（不管报的是 1 还是 2），短按才放摸头动画。
                        final boolean down = (k == 1 || k == 2);
                        if (down && !lastDown) {
                            headDownAt = System.currentTimeMillis();
                            ui.postDelayed(headPttStart, 220);
                        }
                        if (!down && lastDown) {
                            ui.removeCallbacks(headPttStart);
                            long held = System.currentTimeMillis() - headDownAt;
                            if (pttOn.get()) stopPtt();
                            else if (held < 220) ui.post(new Runnable() { public void run() { onHeadPat(1); } });
                            log("HEAD up held=" + held + "ms ptt=" + pttOn.get());
                        }
                        lastDown = down;
                    }
                } catch (Throwable t) { }
                try { Thread.sleep(60); } catch (InterruptedException e) { return; }
            }
        }});
        headThread.setDaemon(true);
        headThread.start();
    }

    private void stopHeadPoll() {
        headPolling = false;
        headThread = null;
        if (pttOn.get()) stopPtt();
    }

    /** 摸头（头键 1 = HEADKEY_STATE_AWAKEN）：只放一遍摸头动画，不开麦。 */
    private void onHeadPat(int state) {
        log("HEAD pat state=" + state);
        if (avatar != null && avatar.hasPack()) avatar.playPat();
        setStatus("嘿嘿…");
        ui.postDelayed(new Runnable() { public void run() {
            if (!thinking && !pttOn.get() && !muted) setStatus("待机");
        }}, 1200);
    }

    /** 点台词框：开始 / 停止聆听。 */
    private final View.OnClickListener talkClick = new View.OnClickListener() {
        public void onClick(View v) {
            if (menuPanel != null && menuPanel.getVisibility() == View.VISIBLE) {
                toggleMenu();                          // 先收菜单
            } else if (pttOn.get()) {
                stopPtt();
            } else {
                startPtt();
            }
        }
    };

    private void startPtt() {
        if (pttOn.getAndSet(true)) return;
        // 唤醒监听先让出麦克风，等它真的释放再开 PTT
        if (wake != null) wake.pauseNow();
        setStatus("录音中… 松开结束");
        new Thread(new Runnable() { public void run() {
            try { Thread.sleep(80); } catch (InterruptedException ignored) { }
            int min = AudioRecord.getMinBufferSize(16000,
                    AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT);
            int bufSize = Math.max(min, 16000 * 2 / 5);
            AudioRecord ar = null;
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            try {
                ar = new AudioRecord(MediaRecorder.AudioSource.MIC, 16000,
                        AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, bufSize);
                ar.startRecording();
                short[] buf = new short[320];
                while (pttOn.get() && out.size() < 16000 * 2 * 15) {
                    int n = ar.read(buf, 0, buf.length);
                    if (n > 0) writeShorts(out, buf, n);
                }
            } catch (Throwable t) {
                log("PTT 录音失败: " + t);
            } finally {
                try { if (ar != null) { ar.stop(); ar.release(); } } catch (Throwable t) { }
            }
            byte[] pcm = out.toByteArray();
            log("PTT bytes=" + pcm.length);
            if (pcm.length > 16000 * 2 * 0.3) submit(pcm);
            else setStatus("待机");
        }}).start();
    }

    private void stopPtt() {
        pttOn.set(false);
    }

    private static double rms(short[] b, int n) {
        double s = 0;
        for (int i = 0; i < n; i++) { double v = b[i]; s += v * v; }
        return n == 0 ? 0 : Math.sqrt(s / n);
    }

    private static void writeShorts(ByteArrayOutputStream out, short[] b, int n) {
        for (int i = 0; i < n; i++) {
            out.write(b[i] & 0xff);
            out.write((b[i] >> 8) & 0xff);
        }
    }

    /* ---------------- pipeline ---------------- */

    private void submit(final byte[] pcm) {
        thinking = true;
        setStatus("识别中…");
        net.execute(new Runnable() { public void run() {
            String text = null;
            try {
                text = asr(pcm);
            } catch (Throwable t) {
                log("ASR 错误: " + t);
            }
            if (text == null || text.trim().length() == 0) {
                thinking = false;
                setStatus("没听清，请再说一次");
                return;
            }
            final String t = text.trim();
            ui.post(new Runnable() { public void run() { addBubble(t, true); } });
            log("ASR: " + t);
            turnBody(t);
        }});
    }

    /**
     * 一輪對話：判斷是否聯網 → 搜索 → 帶資料問模型 → 氣泡 + 語音。
     * 必須在 net 執行緒上跑。
     */
    private void turnBody(final String text) {
        thinking = true;
        try { robotMove.stop(); } catch (Throwable ignored) { }
        String ctx = "";
        String sources = "";
        // 先把佔位氣泡掛上去：語音到達前只顯示這行
        final TextView[] bubble = new TextView[1];
        final java.util.concurrent.CountDownLatch latch =
                new java.util.concurrent.CountDownLatch(1);
        ui.post(new Runnable() { public void run() {
            // 占位气泡先不写字：用户刚说的那句留在台词框里，等回复开始吐字再换人
            bubble[0] = addBubbleView(false);
            latch.countDown();
        }});
        try { latch.await(3, java.util.concurrent.TimeUnit.SECONDS); } catch (InterruptedException e) { }
        setStatus(PENDING_HINT);

        final boolean useAgent = agentOn && agentUrl.length() > 0;
        if (useAgent) setStatus("后端处理中…");

        if (!useAgent && shouldSearch(text)) {
            long t0 = System.currentTimeMillis();
            try {
                String q = rewriteQuery(text);
                List<WebSearch.Item> items = WebSearch.query(searchUrl, q, 5, true, 25000);
                ctx = WebSearch.buildContext(items, q);
                sources = WebSearch.buildSources(items, 3);
                log("SEARCH '" + q + "' n=" + items.size() + " ctx=" + ctx.length()
                        + " " + (System.currentTimeMillis() - t0) + "ms");
            } catch (Throwable t) {
                log("SEARCH 失败: " + t);
            }
        }
        String stateNote = "";
        String block = robotMove.blockReason();
        if (block.length() > 0) {
            stateNote = "机器人的状态显示：" + block + "。如果用户要求走动，先提醒一句注意，"
                    + "然后照常给出移动 JSON（系统会尝试下发）。";
            log("STATE blocked: " + block);
        }
        String reply;
        try {
            reply = useAgent ? agentChat(text) : deepseek(text, ctx, stateNote);
        } catch (Throwable e) {
            reply = useAgent ? "后端没响应，我先用本地模式。" : "网络或接口出错，请检查设置。";
            log("回复失败: " + e);
            if (useAgent) {
                agentOn = false;
                getSharedPreferences("cfg", 0).edit().putBoolean("agentOn", false).commit();
                updateBackendBtn();
            }
        }
        if (reply == null || reply.trim().length() == 0) reply = "嗯，我在。";

        // 先取回語音，等聲音到了才把答案吐出來（期間保持「OPC創業中，少話」）
        File audio = null;
        try {
            audio = tts(WebSearch.speakable(reply));
        } catch (Throwable t) {
            log("TTS 错误: " + t);
        }

        final JSONObject ui = pendingUi;
        pendingUi = null;
        String uiBubble = ui != null ? ui.optString("bubble", "") : "";
        final String r = uiBubble.length() > 0 ? uiBubble : reply;
        final String src = sources;
        final TextView tv = bubble[0];
        if (tv != null) typeWrite(tv, r, src);
        if (ui != null) applyUi(ui);
        // 執行動作（有 JSON 才動），並在 ms 後強制停
        RobotMove.Cmd cmd = pendingMove;
        pendingMove = null;
        if (cmd == null && !useAgent) {
            cmd = RobotMove.guess(text);
            if (cmd != null) log("MOVE fallback-guess " + cmd);
        }
        executeCmd(cmd);
        runAgentActions();
        if (audio != null) {
            setStatus("说话中…");
            muted = true;
            playSync(audio);
        } else {
            log("TTS 无返回");
        }
        finishSpeaking();
    }

    /** 上一次動作排的「到點自動停」。新動作進來要先撤掉，否則短動作的計時會把長動作掐斷。 */
    private Runnable pendingStop;

    private void cancelPendingStop() {
        if (pendingStop != null) {
            ui.removeCallbacks(pendingStop);
            pendingStop = null;
        }
    }

    /** 執行一個動作指令（對話與 SKILL 廣播共用）。 */
    private void executeCmd(final RobotMove.Cmd mv) {
        if (mv == null) return;
        cancelPendingStop();          // 一句話被模型拆成多個 walk 時，以最後一個為準
        if (!"stop".equals(mv.dir)) {
            String why = robotMove.blockReason();
            if (why.length() > 0) log("MOVE warn: " + why + "（仍下發指令）");
        }
        if ("power".equals(mv.kind)) {
            shutdownSequence();
            return;
        }
        log("DIAG " + robotMove.diag());
        if (!"stop".equals(mv.dir) && robotMove.ensureMovable()) {
            log("DIAG wheels switch was OFF -> turned ON");
        }
        log("WHEEL before " + robotMove.wheelState());
        boolean ok = robotMove.exec(mv);
        log("MOVE exec " + mv + " ok=" + ok);
        ui.postDelayed(new Runnable() { public void run() {
            log("WHEEL during " + robotMove.wheelState());
        }}, 450);
        if ("nav".equals(mv.kind)) {
            log("NAV started (" + robotMove.navState() + ")，不做自動停");
            // 回充时自己说一句（原厂 speech 删掉后没人说了）
            try {
                if ("dock".equals(mv.dir)) KioskService.say(this, "我回充电桩啦～");
            } catch (Throwable ignored) { }
                for (int k = 1; k <= 10; k++) {
                    final int step = k;
                    ui.postDelayed(new Runnable() { public void run() {
                        log("NAV+" + (step * 2) + "s " + robotMove.dockState());
                    }}, k * 2000L);
                }
            for (int k = 1; k <= 10; k++) {
                final int step = k;
                ui.postDelayed(new Runnable() { public void run() {
                    log("NAV+" + (step * 2) + "s " + robotMove.navState()
                            + " | " + robotMove.wheelState());
                }}, k * 2000L);
            }
        } else if (mv.dist > 0 || mv.turn > 0) {
            // 定距/定角由下位機 MCU 自己閉環停車；這裡只觀測里程，絕不補一刀 stop
            log("MOVE fixed " + (mv.dist > 0 ? ("dist=" + mv.dist + "mm") : ("turn=" + mv.turn + "deg")));
            for (int k = 1; k <= 12; k++) {
                final int step = k;
                ui.postDelayed(new Runnable() { public void run() {
                    log("ODOM+" + (step * 250) + "ms " + robotMove.wheelState());
                }}, k * 250L);
            }
        } else if (!"stop".equals(mv.dir)) {
            pendingStop = new Runnable() { public void run() {
                robotMove.stop();
                pendingStop = null;
                log("MOVE auto-stop after " + mv.ms + "ms; WHEEL " + robotMove.wheelState());
            }};
            ui.postDelayed(pendingStop, mv.ms);
        }
    }

    private String lastSkillJson = "";
    private long lastSkillTs = 0;

    /** 執行後端下發的動作（技能由 App 本地落地，不再需要 adb 橋）。
     *  「直行 1 米然後左轉 90 度」這種會被模型拆成多條動作 —— 全部排進隊列按順序跑，
     *  每條等它真的停下再發下一條（以前是連發，後一條直接把前一條打斷）。 */
    private void runAgentActions() {
        JSONArray acts = pendingActions;
        pendingActions = null;
        if (acts == null) return;
        List<RobotMove.Cmd> cmds = new ArrayList<RobotMove.Cmd>();
        for (int i = 0; i < acts.length(); i++) {
            JSONObject a = acts.optJSONObject(i);
            if (a == null) continue;
            JSONObject js = a.optJSONObject("json");
            if (js == null) continue;
            RobotMove.Cmd c = RobotMove.parse(js.toString(), new StringBuilder());
            if (c == null) { log("AGENT action parse fail " + js); continue; }
            cmds.add(c);
        }
        if (cmds.isEmpty()) return;
        synchronized (moveQueue) { moveQueue.clear(); }      // 新指令覆蓋還沒跑的舊隊列
        for (RobotMove.Cmd c : cmds) {
            if ("nav".equals(c.kind) || "power".equals(c.kind) || "stop".equals(c.dir)) {
                log("AGENT exec (immediate) " + c);
                executeCmd(c);
            } else {
                synchronized (moveQueue) { moveQueue.add(c); }
            }
        }
        drainMoveQueue();
    }

    private void drainMoveQueue() {
        if (motionBusy) return;
        motionBusy = true;
        motionExec.execute(new Runnable() { public void run() {
            try {
                while (true) {
                    RobotMove.Cmd c;
                    synchronized (moveQueue) { c = moveQueue.poll(); }
                    if (c == null) break;
                    log("SEQ exec " + c);
                    executeCmd(c);
                    waitMotionDone(c);
                }
                log("SEQ done");
            } catch (Throwable t) { log("SEQ err " + t); }
            finally { motionBusy = false; }
        }});
    }

    /** 等這一段動作真的走完再發下一段。定距/定角是 MCU 自己閉環停車，這裡只觀測輪速。 */
    private void waitMotionDone(RobotMove.Cmd c) {
        if (!"wheel".equals(c.kind)) {
            try { Thread.sleep(Math.min(Math.max(c.ms, 200), 1500)); } catch (InterruptedException e) { }
            return;
        }
        long t0 = System.currentTimeMillis();
        long cap = Math.max(c.ms, 600) + 4000L;
        boolean started = false;
        int still = 0;
        try { Thread.sleep(200); } catch (InterruptedException e) { return; }
        while (true) {
            long el = System.currentTimeMillis() - t0;
            if (el > cap) { log("SEQ timeout " + el + "ms"); break; }
            int l = robotMove.wheelSpeed(true);
            int r = robotMove.wheelSpeed(false);
            if (l < 0 || r < 0) break;                    // 讀不到輪速 → 直接靠時間兜底
            l = Math.abs(l); r = Math.abs(r);
            if (l > 0 || r > 0) { started = true; still = 0; }
            else if (started) { still++; if (still >= 2) break; }   // 連續兩次為 0 = 停穩了
            else if (el > 2500) break;                    // 壓根沒動（面罩開著/被擋）→ 不乾等
            try { Thread.sleep(150); } catch (InterruptedException e) { return; }
        }
        log("SEQ motion done in " + (System.currentTimeMillis() - t0) + "ms");
    }

    /** 關機：說關就關，不再要求先回充電樁；等告別語音播完再斷電。 */
    private volatile boolean pendingShutdown = false;
    private volatile boolean poweredOff = false;

    private void shutdownSequence() {
        if (pendingShutdown) return;
        pendingShutdown = true;
        log("POWER: shutdown queued (no dock)");
        if (wake != null) wake.stop();          // 關機前先放掉麥克風
        ui.post(new Runnable() { public void run() { setStatus("晚安…"); }});
        // 兜底：萬一 TTS 掛了、告別沒播成，15 秒後也照樣關機
        new Thread(new Runnable() { public void run() {
            try { Thread.sleep(15000); } catch (InterruptedException ignored) { }
            doPowerOff("watchdog");
        }}, "power-watchdog").start();
    }

    private void doPowerOff(String why) {
        if (poweredOff) return;
        poweredOff = true;
        log("POWER: powerOff (" + why + ")");
        robotMove.powerOff(this);
    }

    /** 技能通道：com.dsh.ai.SKILL --es json '{"move":{...}}'，不經過對話。 */
    private void handleSkill(String json) {
        long now = System.currentTimeMillis();
        if (json.equals(lastSkillJson) && now - lastSkillTs < 2000) {
            log("SKILL dup ignored: " + json);
            return;
        }
        lastSkillJson = json;
        lastSkillTs = now;
        StringBuilder junk = new StringBuilder();
        final RobotMove.Cmd cmd = RobotMove.parse(json, junk);
        if (cmd == null) { log("SKILL parse fail: " + json); return; }
        log("SKILL " + cmd);
        net.execute(new Runnable() { public void run() { executeCmd(cmd); } });
    }

    private boolean shouldSearch(String text) {
        if ("off".equals(searchMode)) return false;
        if ("on".equals(searchMode)) return true;
        return WebSearch.needsSearch(text);
    }

    /** 用模型把口語問題改寫成搜索關鍵詞（失敗則用本地兜底規則）。 */
    private String rewriteQuery(String text) {
        String fallback = WebSearch.fallbackQuery(text);
        try {
            JSONArray msgs = new JSONArray();
            msgs.put(msg("system", "你是搜索关键词生成器。把用户的话改写成一行中文搜索关键词："
                    + "去掉「请问/帮我/你知道/一下」等口语，保留人名、地名、产品名和时间词；"
                    + "不要标点、不要引号、不要解释，只输出关键词。"));
            msgs.put(msg("user", text));
            String k = deepseekRaw(msgs, 24, 0.0).replace("\n", " ").trim();
            k = k.replaceAll("^[\"'「『【]+|[\"'」』】。，,、：:]+$", "").trim();
            log("rewrite '" + text + "' -> '" + k + "'");
            if (k.length() >= 2) return k.length() > 60 ? k.substring(0, 60) : k;
        } catch (Throwable t) {
            log("rewrite 失败: " + t);
        }
        return fallback.length() > 0 ? fallback : text;
    }

    private static JSONObject msg(String role, String content) throws Exception {
        JSONObject o = new JSONObject();
        o.put("role", role);
        o.put("content", content);
        return o;
    }

    private static String nowText() {
        return new java.text.SimpleDateFormat("yyyy-MM-dd HH:mm", java.util.Locale.CHINA)
                .format(new java.util.Date());
    }

    private void playSync(File f) {
        final java.util.concurrent.CountDownLatch latch = new java.util.concurrent.CountDownLatch(1);
        MediaPlayer mp = new MediaPlayer();
        try {
            mp.setDataSource(f.getAbsolutePath());
            mp.prepare();
            mp.setOnCompletionListener(new MediaPlayer.OnCompletionListener() {
                public void onCompletion(MediaPlayer m) { latch.countDown(); }
            });
            mp.setOnErrorListener(new MediaPlayer.OnErrorListener() {
                public boolean onError(MediaPlayer m, int w, int e) { latch.countDown(); return true; }
            });
            mp.start();
            latch.await(60, java.util.concurrent.TimeUnit.SECONDS);
        } catch (Throwable t) {
            log("播放失败: " + t);
        } finally {
            try { mp.release(); } catch (Throwable t) { }
        }
    }

    private void finishSpeaking() {
        ui.postDelayed(new Runnable() { public void run() {
            muted = false;
            thinking = false;
            if (pendingShutdown) {
                setStatus("晚安…");
                ui.postDelayed(new Runnable() { public void run() {
                    doPowerOff("after farewell");
                }}, 1200);
                return;
            }
            if (wake != null) wake.resume();
            setStatus(wakeOn ? "待机 · 说「" + wakePhrase + "」" : "待机");
        }}, 500);
    }

    private void onSend() {
        String t = inputTxt.getText().toString().trim();
        if (t.length() == 0) return;
        inputTxt.setText("");
        hideKeyboard();
        addBubble(t, true);
        thinking = true;
        net.execute(new Runnable() { public void run() { turnBody(t); } });
    }

    /* ---------------- HTTP ---------------- */

    private String asr(byte[] pcm) throws Exception {
        byte[] wav = wav(pcm, 16000, 1, 16);
        String boundary = "----dsh" + System.currentTimeMillis();
        ByteArrayOutputStream body = new ByteArrayOutputStream();
        body.write(("--" + boundary + "\r\n").getBytes("UTF-8"));
        body.write("Content-Disposition: form-data; name=\"file\"; filename=\"a.wav\"\r\n".getBytes("UTF-8"));
        body.write("Content-Type: audio/wav\r\n\r\n".getBytes("UTF-8"));
        body.write(wav);
        body.write(("\r\n--" + boundary + "\r\n").getBytes("UTF-8"));
        body.write("Content-Disposition: form-data; name=\"model\"\r\n\r\nwhisper-1\r\n".getBytes("UTF-8"));
        body.write(("--" + boundary + "\r\n").getBytes("UTF-8"));
        body.write("Content-Disposition: form-data; name=\"language\"\r\n\r\nzh\r\n".getBytes("UTF-8"));
        body.write(("--" + boundary + "--\r\n").getBytes("UTF-8"));

        HttpURLConnection c = (HttpURLConnection) new URL(asrUrl).openConnection();
        c.setDoOutput(true);
        c.setRequestMethod("POST");
        c.setRequestProperty("Content-Type", "multipart/form-data; boundary=" + boundary);
        c.setFixedLengthStreamingMode(body.size());
        c.setConnectTimeout(8000);
        c.setReadTimeout(120000);
        OutputStream os = c.getOutputStream();
        os.write(body.toByteArray());
        os.flush();
        os.close();
        int code = c.getResponseCode();
        String resp = readAll(code >= 200 && code < 300 ? c.getInputStream() : c.getErrorStream());
        log("ASR HTTP " + code + " " + (resp.length() > 120 ? resp.substring(0, 120) : resp));
        if (code < 200 || code >= 300) throw new RuntimeException("ASR HTTP " + code);
        JSONObject o = new JSONObject(resp);
        return o.optString("text", "");
    }

    private File tts(String text) throws Exception {
        return ttsTo(text, "reply");
    }

    /** 合成并存到 cacheDir/<base>.mp3|wav；不同 base 互不覆盖（唤醒应答单独一份）。 */
    private File ttsTo(String text, String base) throws Exception {
        JSONObject b = new JSONObject();
        b.put("model", "kokoro");
        b.put("voice", ttsVoice);
        b.put("input", text);
        b.put("response_format", "mp3");
        byte[] payload = b.toString().getBytes("UTF-8");

        HttpURLConnection c = (HttpURLConnection) new URL(ttsUrl).openConnection();
        c.setDoOutput(true);
        c.setRequestMethod("POST");
        c.setRequestProperty("Content-Type", "application/json; charset=utf-8");
        c.setFixedLengthStreamingMode(payload.length);
        c.setConnectTimeout(8000);
        c.setReadTimeout(120000);
        OutputStream os = c.getOutputStream();
        os.write(payload);
        os.flush();
        os.close();
        int code = c.getResponseCode();
        if (code < 200 || code >= 300) {
            log("TTS HTTP " + code + " " + readAll(c.getErrorStream()));
            return null;
        }
        String ct = c.getContentType();
        boolean mp3 = ct != null && ct.contains("mpeg");
        InputStream is = c.getInputStream();
        File f = new File(getCacheDir(), base + (mp3 ? ".mp3" : ".wav"));
        new File(getCacheDir(), base + (mp3 ? ".wav" : ".mp3")).delete();
        FileOutputStream fo = new FileOutputStream(f);
        byte[] buf = new byte[8192];
        int n;
        while ((n = is.read(buf)) > 0) fo.write(buf, 0, n);
        fo.close();
        is.close();
        log("TTS ok " + f.length() + " bytes");
        return f;
    }

    /** DeepSeek 原生调用：返回 assistant content。 */
    private String deepseekRaw(JSONArray msgs, int maxTokens, double temp) throws Exception {
        if (apiKey.length() == 0) throw new RuntimeException("缺少 API Key");
        JSONObject body = new JSONObject();
        body.put("model", "deepseek-chat");
        body.put("messages", msgs);
        body.put("stream", false);
        body.put("max_tokens", maxTokens);
        body.put("temperature", temp);

        HttpsURLConnection c = (HttpsURLConnection) new URL(
                "https://api.deepseek.com/chat/completions").openConnection();
        c.setSSLSocketFactory(sslCtx().getSocketFactory());
        c.setRequestMethod("POST");
        c.setRequestProperty("Content-Type", "application/json; charset=utf-8");
        c.setRequestProperty("Authorization", "Bearer " + apiKey);
        c.setConnectTimeout(15000);
        c.setReadTimeout(60000);
        c.setDoOutput(true);
        OutputStream os = c.getOutputStream();
        os.write(body.toString().getBytes("UTF-8"));
        os.flush();
        os.close();
        int code = c.getResponseCode();
        String resp = readAll(code >= 200 && code < 300 ? c.getInputStream() : c.getErrorStream());
        log("DeepSeek HTTP " + code + " tokens=" + maxTokens);
        if (code < 200 || code >= 300) throw new RuntimeException("HTTP " + code + " " + resp);
        JSONObject o = new JSONObject(resp);
        return o.getJSONArray("choices").getJSONObject(0)
                .getJSONObject("message").getString("content");
    }

    /** 只帶 DigiCert Global Root G2 的 TLS 1.2 上下文（Android 4.4 老根證書鏈）。 */
    private SSLContext sslCtx() throws Exception {
        CertificateFactory cfac = CertificateFactory.getInstance("X.509");
        Certificate ca = cfac.generateCertificate(
                new ByteArrayInputStream(ROOT_PEM.getBytes("UTF-8")));
        KeyStore ks = KeyStore.getInstance(KeyStore.getDefaultType());
        ks.load(null, null);
        ks.setCertificateEntry("digicert_g2", ca);
        TrustManagerFactory tmf = TrustManagerFactory.getInstance(
                TrustManagerFactory.getDefaultAlgorithm());
        tmf.init(ks);
        SSLContext ctx = SSLContext.getInstance("TLSv1.2");
        ctx.init(null, tmf.getTrustManagers(), null);
        return ctx;
    }

    /**
     * 一輪問答。ctx 非空時把它作為【聯網搜索資料】附在本次 user 訊息後，
     * 只影響這一輪，history 裡仍存乾淨的用戶話術。
     */
    private String deepseek(String userText, String ctx, String stateNote) throws Exception {
        if (apiKey.length() == 0) return "还没有配置 DeepSeek API Key：长按顶部标题设置。";
        boolean online = ctx != null && ctx.length() > 0;
        String sysText = "你是一台服务机器人的 AI 助手。回答简洁、口语化，适合语音播报，不超过 40 字。";
        if (stateNote != null && stateNote.length() > 0) {
            sysText += "\n【当前状态】" + stateNote;
        }
        sysText += "\n【动作协议·必须遵守】你能控制轮子、头部和左右翅膀。"
                + "只要用户要求机器人做动作（走/退/转/停、挥手/招手/动手、点头/摇头/转头），"
                + "你必须在回覆最后另起一行、只输出一个 JSON，否则机器人不会动："
                + "\n轮子走动：{\"move\":{\"dir\":\"forward|back|left|right|stop\",\"speed\":80,\"ms\":1000}}"
                + "\n定距前进：{\"move\":{\"dir\":\"forward|back\",\"dist\":1000,\"speed\":150}}（dist 单位毫米，10~3000）"
                + "\n定角转向：{\"move\":{\"dir\":\"left|right\",\"turn\":90,\"speed\":150}}（turn 单位度，1~360）"
                + "\n头部转动：{\"act\":{\"part\":\"head\",\"dir\":\"left|right|center|nod|shake\",\"angle\":120,\"ms\":800}}"
                + "\n翅膀动作：{\"act\":{\"part\":\"wing\",\"dir\":\"up|down|wave\",\"ms\":1200}}"
                + "\n回充电桩：{\"move\":{\"dir\":\"dock\"}}（用户说「回充电桩/去充电/回桩」时用）"
                + "\n速度 20~150（默认 60），定时走动 ms 300~12000；头部 angle 0~240（120 是正前方）。"
                + "有 dist/turn 时下位机自己按毫米/度停车，不用 ms。"
                + "「挥手/动手/招手/打招呼」用 wing wave；「点头/摇头」用 head nod/shake；"
                + "左转右转指车体转向。用户说「走一米/往前半米/后退30厘米」用 dist（1000/500/300）；"
                + "说「左转90度/转个方向」用 turn；只说「往前走」不带距离才用 ms。"
                + "JSON 不计入 40 字，不要只说「我挥了」而不给 JSON；"
                + "用户没提动作才不输出 JSON。";
        if (online) {
            sysText += "\n现在是 " + nowText() + "。下面附有刚刚联网搜索到的资料，"
                    + "请优先依据资料回答，说具体数字和名字；资料不足或互相矛盾就直说不确定，不要编造。"
                    + "回答控制在 45 字内，一句完整的话，不要带编号、链接或「根据搜索」这类话。";
        }
        JSONArray msgs = new JSONArray();
        msgs.put(msg("system", sysText));
        for (JSONObject h : history) msgs.put(h);
        String userContent = online ? (userText + "\n\n【联网搜索资料】\n" + ctx) : userText;
        msgs.put(msg("user", userContent));

        String content = deepseekRaw(msgs, 128, 0.7);
        StringBuilder cleaned = new StringBuilder();
        RobotMove.Cmd mv = RobotMove.parse(content, cleaned);
        if (mv != null) {
            content = cleaned.toString();
            pendingMove = mv;
            log("MOVE cmd " + mv);
        }
        content = content.replace("\n", " ").trim();
        if (content.length() > 60) {
            // 尽量在句末断开；没有句号就退到逗号；都没有才硬切 60 字
            int cut = -1;
            for (int i = 59; i >= 20; i--) {
                if ("。！？；!?;".indexOf(content.charAt(i)) >= 0) { cut = i + 1; break; }
            }
            if (cut < 0) {
                for (int i = 59; i >= 20; i--) {
                    if ("，,、：:".indexOf(content.charAt(i)) >= 0) { cut = i + 1; break; }
                }
            }
            content = content.substring(0, cut > 0 ? cut : 60);
            // 被逗号截断时補个句号，念起来不像断在半句
            if (content.length() > 0 && "，,、：:".indexOf(content.charAt(content.length() - 1)) >= 0) {
                content = content.substring(0, content.length() - 1) + "。";
            }
        }
        log("reply " + content.length() + " chars online=" + online + " > " + content);
        JSONObject hu = new JSONObject();
        hu.put("role", "user"); hu.put("content", userText);
        JSONObject ha = new JSONObject();
        ha.put("role", "assistant"); ha.put("content", content);
        history.add(hu);
        history.add(ha);
        while (history.size() > 12) history.remove(0);
        return content;
    }

    private static byte[] wav(byte[] pcm, int rate, int ch, int bits) {
        int len = pcm.length;
        byte[] h = new byte[44];
        h[0] = 'R'; h[1] = 'I'; h[2] = 'F'; h[3] = 'F';
        putInt(h, 4, 36 + len);
        h[8] = 'W'; h[9] = 'A'; h[10] = 'V'; h[11] = 'E';
        h[12] = 'f'; h[13] = 'm'; h[14] = 't'; h[15] = ' ';
        putInt(h, 16, 16);
        putShort(h, 20, 1);
        putShort(h, 22, ch);
        putInt(h, 24, rate);
        putInt(h, 28, rate * ch * bits / 8);
        putShort(h, 32, ch * bits / 8);
        putShort(h, 34, bits);
        h[36] = 'd'; h[37] = 'a'; h[38] = 't'; h[39] = 'a';
        putInt(h, 40, len);
        byte[] out = new byte[44 + len];
        System.arraycopy(h, 0, out, 0, 44);
        System.arraycopy(pcm, 0, out, 44, len);
        return out;
    }

    private static void putInt(byte[] b, int o, int v) {
        b[o] = (byte) (v & 0xff); b[o + 1] = (byte) ((v >> 8) & 0xff);
        b[o + 2] = (byte) ((v >> 16) & 0xff); b[o + 3] = (byte) ((v >> 24) & 0xff);
    }

    private static void putShort(byte[] b, int o, int v) {
        b[o] = (byte) (v & 0xff); b[o + 1] = (byte) ((v >> 8) & 0xff);
    }

    private static String readAll(InputStream is) throws Exception {
        if (is == null) return "";
        BufferedReader r = new BufferedReader(new InputStreamReader(is, "UTF-8"));
        StringBuilder sb = new StringBuilder();
        String line;
        while ((line = r.readLine()) != null) sb.append(line).append('\n');
        r.close();
        return sb.toString().trim();
    }

    private void hideKeyboard() {
        try {
            InputMethodManager im = (InputMethodManager) getSystemService(INPUT_METHOD_SERVICE);
            im.hideSoftInputFromWindow(inputTxt.getWindowToken(), 0);
        } catch (Throwable t) { }
    }

    private void log(String s) {
        String line = (System.currentTimeMillis() % 100000) + " " + s + "\n";
        try {
            File dir = getCacheDir();
            if (dir != null) {
                File f = new File(dir, "ai.log");
                java.io.FileWriter w = new java.io.FileWriter(f, true);
                w.write(line);
                w.close();
            }
        } catch (Throwable t) { }
        // /sdcard/ai.log 方便 adb pull 排查（無需 root）
        try {
            File f = new File("/sdcard/ai.log");
            if (f.length() > 512 * 1024) f.delete();
            java.io.FileWriter w = new java.io.FileWriter(f, true);
            w.write(line);
            w.close();
        } catch (Throwable t) { }
    }

    @Override protected void onResume() {
        super.onResume();
        visible = true;
        startHeadPoll();
        startPresence();
        if (wake != null) wake.resume();
        setStatus(wakeOn ? "待机 · 说「" + wakePhrase + "」" : "待机");
    }

    @Override protected void onPause() {
        visible = false;
        stopPresence();
        stopHeadPoll();
        if (wake != null) wake.pauseNow();
        super.onPause();
    }

    @Override public void onBackPressed() { hideKeyboard(); }

    @Override protected void onDestroy() {
        visible = false;
        guardRunning = false;
        stopHeadPoll();
        if (wake != null) { wake.stop(); wake = null; }
        if (player != null) { try { player.release(); } catch (Throwable t) { } }
        net.shutdownNow();
        super.onDestroy();
    }

    /* ---------------- 有人来了就打招呼 ---------------- */

    /** 视觉服务跟 agent 同机、端口 8005；没连后端就不跑。 */
    private String presenceUrl() {
        String u = agentUrl;
        if (u == null || u.length() == 0) return "";
        try {
            int p = u.indexOf("://");
            if (p < 0) return "";
            int c = u.indexOf(':', p + 3);
            if (c < 0) return "";
            return u.substring(0, c) + ":8005/vision/presence";
        } catch (Throwable t) {
            return "";
        }
    }

    private void startPresence() {
        if (presenceSurface == null) return;
        SurfaceHolder sh = presenceSurface.getHolder();
        if (sh.getSurface() == null || !sh.getSurface().isValid()) return;
        String u = presenceUrl();
        if (u.length() == 0) return;
        if (presence == null) {
            presence = new PresenceWatcher(new PresenceWatcher.Listener() {
                public void onGreet(String text) { onPresenceGreet(text); }
            });
            presence.setLogger(new PresenceWatcher.Logger() {
                public void log(String s) { MainActivity.this.log(s); }
            });
        }
        presence.setUrl(u);
        presence.start(sh);
    }

    private void stopPresence() {
        if (presence != null) presence.stop();
    }

    /** 服务端判定"有人来了"：说话/聆听中不打断，其余情况播报 + happy。 */
    private void onPresenceGreet(final String text) {
        String t = text == null ? "" : text.trim();
        if (t.length() == 0) return;
        if (!visible || pttOn.get() || thinking || muted || greeting) {
            log("PRESENCE skip greeting (busy/paused)");
            return;
        }
        greeting = true;
        log("PRESENCE greeting: " + t);
        new Thread(new Runnable() { public void run() {
            try {
                ui.post(new Runnable() { public void run() {
                    LineView line = new LineView(false);
                    line.setText(t);
                    line.attachNow();
                    if (avatar != null) avatar.setFace("happy");
                    if (eyes != null) eyes.setFace("happy");
                }});
                File audio = null;
                try { audio = tts(WebSearch.speakable(t)); } catch (Throwable e) { log("PRESENCE tts fail: " + e); }
                if (audio != null) {
                    setStatus("你好呀…");
                    muted = true;
                    playSync(audio);
                }
                finishSpeaking();
            } finally {
                greeting = false;
            }
        }}).start();
    }

    /* ---------------- eyes ---------------- */

    /** 右上角菜单按钮：三条线，自己画（这台机器的中文字体里没有 ☰）。 */
    public static class MenuGlyph extends View {
        private final Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);

        public MenuGlyph(android.content.Context c) {
            super(c);
            p.setColor(Color.rgb(235, 240, 250));
            p.setStrokeWidth(2.6f);
            p.setStrokeCap(Paint.Cap.ROUND);
        }

        @Override protected void onDraw(Canvas c) {
            float w = getWidth(), h = getHeight();
            float l = w * 0.26f, r = w * 0.74f;
            c.drawLine(l, h * 0.37f, r, h * 0.37f, p);
            c.drawLine(l, h * 0.50f, r, h * 0.50f, p);
            c.drawLine(l, h * 0.63f, r, h * 0.63f, p);
        }
    }

    public static class EyeView extends View {
        private final Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
        private boolean busyFlag = false;
        private String face = "neutral";
        private float t = 0;
        private final Handler h = new Handler(Looper.getMainLooper());
        private final Runnable anim = new Runnable() { public void run() {
            t += 0.05f; invalidate(); h.postDelayed(this, 40);
        }};

        public EyeView(android.content.Context c) {
            super(c);
            h.postDelayed(anim, 40);
        }

        public void setBusy(boolean b) { busyFlag = b; invalidate(); }

        /** 表情由後端下發：neutral/happy/sad/angry/surprised/thinking/love/sleepy。 */
        public void setFace(String f) {
            face = (f == null || f.length() == 0) ? "neutral" : f;
            invalidate();
        }

        @Override protected void onDraw(Canvas c) {
            int w = getWidth(), hh = getHeight();
            float cx = w / 2f, cy = hh / 2f;
            float r = Math.min(w, hh) * 0.26f;

            int eyeR = 255, eyeG = 210, eyeB = 60;
            int mouthR = 180, mouthG = 30, mouthB = 40;
            float pupil = busyFlag ? 0.30f : 0.40f;
            float lookY = 0f, mouthW = 0.7f, mouthH = 0.4f;
            int mouthStyle = 0;              // 0=smile 1=frown 2=flat 3=open
            float eyelid = 0f;
            boolean brows = false;

            String f = face == null ? "neutral" : face;
            if (f.equals("happy")) {
                mouthStyle = 0; mouthW = 0.85f; mouthH = 0.55f;
            } else if (f.equals("sad")) {
                eyeR = 110; eyeG = 150; eyeB = 215;
                mouthR = 90; mouthG = 110; mouthB = 170;
                mouthStyle = 1; lookY = r * 0.10f;
            } else if (f.equals("angry")) {
                eyeR = 255; eyeG = 95; eyeB = 75;
                mouthR = 170; mouthG = 30; mouthB = 30;
                mouthStyle = 1; pupil = 0.34f; brows = true;
            } else if (f.equals("surprised")) {
                eyeR = 255; eyeG = 235; eyeB = 130;
                mouthR = 200; mouthG = 60; mouthB = 60;
                mouthStyle = 3; pupil = 0.55f;
            } else if (f.equals("thinking")) {
                eyeR = 205; eyeG = 205; eyeB = 215;
                mouthR = 150; mouthG = 150; mouthB = 160;
                mouthStyle = 2; lookY = -r * 0.12f;
            } else if (f.equals("love")) {
                eyeR = 255; eyeG = 125; eyeB = 175;
                mouthR = 200; mouthG = 40; mouthB = 80;
                mouthStyle = 0; pupil = 0.45f;
            } else if (f.equals("sleepy")) {
                eyeR = 150; eyeG = 150; eyeB = 165;
                mouthR = 140; mouthG = 140; mouthB = 150;
                mouthStyle = 2; eyelid = 0.55f;
            }

            p.setColor(Color.rgb(eyeR, eyeG, eyeB));
            c.drawCircle(cx - r * 1.25f, cy, r, p);
            c.drawCircle(cx + r * 1.25f, cy, r, p);
            p.setColor(Color.WHITE);
            c.drawCircle(cx - r * 1.25f, cy, r * 0.72f, p);
            c.drawCircle(cx + r * 1.25f, cy, r * 0.72f, p);

            if (eyelid > 0f) {              // 閉眼/困：黑色眼瞼蓋住上半
                p.setColor(Color.BLACK);
                c.drawRect(cx - r * 2.3f, cy - r * 1.2f, cx + r * 2.3f,
                        cy - r * 0.72f + r * 1.44f * eyelid, p);
            }

            float look = (float) Math.sin(t) * r * 0.18f;
            p.setColor(Color.rgb(20, 20, 30));
            float pr = r * pupil;
            c.drawCircle(cx - r * 1.25f + look, cy + lookY, pr, p);
            c.drawCircle(cx + r * 1.25f + look, cy + lookY, pr, p);
            p.setColor(Color.WHITE);
            c.drawCircle(cx - r * 1.25f + look + pr * 0.3f, cy + lookY - pr * 0.3f, pr * 0.3f, p);
            c.drawCircle(cx + r * 1.25f + look + pr * 0.3f, cy + lookY - pr * 0.3f, pr * 0.3f, p);

            if (brows) {                     // 生氣：壓低的眉毛
                p.setColor(Color.rgb(eyeR, eyeG, eyeB));
                p.setStrokeWidth(r * 0.12f);
                p.setStyle(Paint.Style.STROKE);
                c.drawLine(cx - r * 1.9f, cy - r * 1.15f, cx - r * 0.75f, cy - r * 0.85f, p);
                c.drawLine(cx + r * 1.9f, cy - r * 1.15f, cx + r * 0.75f, cy - r * 0.85f, p);
                p.setStyle(Paint.Style.FILL);
            }

            float mTop = cy + r * 1.02f;
            float mw = r * mouthW, mh = r * mouthH;
            p.setColor(Color.rgb(mouthR, mouthG, mouthB));
            p.setStrokeWidth(r * 0.16f);
            p.setStrokeCap(Paint.Cap.ROUND);
            if (mouthStyle == 0) {                 // 微笑：下弯弧線
                RectF mouth = new RectF(cx - mw, mTop - mh * 0.2f, cx + mw, mTop + mh * 1.6f);
                p.setStyle(Paint.Style.STROKE);
                c.drawArc(mouth, 25, 130, false, p);
            } else if (mouthStyle == 1) {           // 難過/生氣：上弯弧線
                RectF mouth = new RectF(cx - mw, mTop + mh * 0.4f, cx + mw, mTop + mh * 2.2f);
                p.setStyle(Paint.Style.STROKE);
                c.drawArc(mouth, 205, 130, false, p);
            } else if (mouthStyle == 2) {           // 平静：短橫線
                p.setStyle(Paint.Style.STROKE);
                c.drawLine(cx - mw * 0.45f, mTop + mh * 0.35f, cx + mw * 0.45f, mTop + mh * 0.35f, p);
            } else {                                // 驚訝：小圓嘴
                p.setStyle(Paint.Style.FILL);
                c.drawCircle(cx, mTop + mh * 0.35f, r * 0.20f, p);
            }
            p.setStyle(Paint.Style.FILL);
        }
    }
}
