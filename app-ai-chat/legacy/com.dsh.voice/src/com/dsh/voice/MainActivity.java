package com.dsh.voice;

import android.app.Activity;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.SharedPreferences;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.method.ScrollingMovementMethod;
import android.util.Log;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import dalvik.system.DexClassLoader;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.ByteArrayInputStream;
import java.io.File;
import java.io.FileReader;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.security.KeyStore;
import java.security.cert.Certificate;
import java.security.cert.CertificateFactory;
import java.util.ArrayList;
import java.util.Iterator;
import java.util.List;

import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.SSLContext;
import javax.net.ssl.TrustManagerFactory;

public class MainActivity extends Activity {

    private static final String ROOT_PEM =
            "-----BEGIN CERTIFICATE-----\n" +
            "MIIDjjCCAnagAwIBAgIQAzrx5qcRqaC7KGSxHQn65TANBgkqhkiG9w0BAQsFADBh\n" +
            "MQswCQYDVQQGEwJVUzEVMBMGA1UEChMMRGlnaUNlcnQgSW5jMRkwFwYDVQQLExB3\n" +
            "d3cuZGlnaWNlcnQuY29tMSAwHgYDVQQDExdEaWdpQ2VydCBHbG9iYWwgUm9vdCBH\n" +
            "MjAeFw0xMzA4MDExMjAwMDBaFw0zODAxMTUxMjAwMDBaMGExCzAJBgNVBAYTAlVT\n" +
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


    private static final String TAG = "DSVOICE";
    private static final String ACTION_RESULT = "com.efrobot.speech.action.PUSH_RECOGNITION_RESULTS";
    private static final String ACTION_START  = "com.efrobot.speech.action.SPEECH_START";
    private static final String ACTION_TTS    = "com.efrobot.speech.voice.ACTION_TTS";
    private static final String ACTION_WAKE   = "com.efrobot.speech.action.WAKE_UP_SPEECH";
    private static final String SPEECH_PKG    = "cn.efrobot.speech";

    private TextView status, logView;
    private EditText keyEdit;
    private Button startBtn, stopBtn, testBtn;
    private final Handler ui = new Handler(Looper.getMainLooper());
    private final StringBuilder logBuf = new StringBuilder();
    private final List<JSONObject> history = new ArrayList<JSONObject>();
    private boolean running = false;
    private Object mgr;
    private Class<?> rmClass;
    private boolean busy = false;
    private BroadcastReceiver rx;

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        buildUi();
        getWindow().setSoftInputMode(android.view.WindowManager.LayoutParams.SOFT_INPUT_STATE_HIDDEN);
        keyEdit.clearFocus();
        SharedPreferences sp = getSharedPreferences("cfg", 0);
        String k = sp.getString("key", "");
        if (k.length() == 0) k = readKeyFile();
        keyEdit.setText(k);
        rx = new BroadcastReceiver() {
            @Override public void onReceive(Context c, Intent i) {
                String act = i.getAction();
                StringBuilder sb = new StringBuilder("RX " + act);
                Bundle e = i.getExtras();
                if (e != null) {
                    for (String k : e.keySet()) {
                        Object v = e.get(k);
                        sb.append("\n   ").append(k).append(" = ").append(String.valueOf(v));
                        if (v instanceof byte[]) sb.append(" (bytes ").append(((byte[]) v).length).append(")");
                    }
                }
                log(sb.toString());
                if (ACTION_WAKE.equals(act)) {
                    ui.post(new Runnable() { public void run() { startConversation(); } });
                }
                if (ACTION_RESULT.equals(act)) {
                    String text = pickText(i);
                    if (text != null && text.trim().length() > 0) onRecognized(text.trim());
                }
            }
        };
        IntentFilter f = new IntentFilter(ACTION_RESULT);
        f.addAction(ACTION_WAKE);
        registerReceiver(rx, f);
        log("就绪。填入 DeepSeek API Key 后点“开始”。");
        initSdk();
    }

    private void buildUi() {
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(24, 24, 24, 24);

        status = new TextView(this);
        status.setTextSize(22);
        status.setText("待机");
        root.addView(status);

        keyEdit = new EditText(this);
        keyEdit.setHint("DeepSeek API Key (sk-...)");
        keyEdit.setTextSize(14);
        root.addView(keyEdit);

        LinearLayout row = new LinearLayout(this);
        row.setOrientation(LinearLayout.HORIZONTAL);
        startBtn = new Button(this); startBtn.setText("开始");
        stopBtn  = new Button(this); stopBtn.setText("停止");
        testBtn  = new Button(this); testBtn.setText("测试");
        row.addView(startBtn); row.addView(stopBtn); row.addView(testBtn);
        root.addView(row);

        ScrollView sc = new ScrollView(this);
        logView = new TextView(this);
        logView.setTextSize(13);
        logView.setMovementMethod(new ScrollingMovementMethod());
        sc.addView(logView);
        root.addView(sc, new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f));

        setContentView(root);

        startBtn.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) { start(); }
        });
        stopBtn.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) { stop(); }
        });
        testBtn.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) {
                onRecognized("你好，介绍一下你自己");
            }
        });
    }

    private String readKeyFile() {
        try {
            File f = new File("/sdcard/deepseek_key.txt");
            if (!f.exists()) return "";
            BufferedReader r = new BufferedReader(new FileReader(f));
            String s = r.readLine();
            r.close();
            return s == null ? "" : s.trim();
        } catch (Throwable t) { return ""; }
    }

    private String pickText(Intent i) {
        String[] keys = {"speechRecognationResult", "result", "text", "content", "speechResult"};
        for (String k : keys) {
            String v = i.getStringExtra(k);
            if (v != null && v.trim().length() > 0) return v;
        }
        return null;
    }

    private int retry = 0;
    private final Runnable watchdog = new Runnable() { public void run() {
        if (!running || busy) return;
        if (retry < 3) {
            retry++;
            log("等待识别超时，重试 " + retry + "/3");
            sendSpeechStart();
        } else {
            log("连续超时，停止");
            stop();
        }
    }};

    private void start() {
        if (running) return;
        startConversation();
    }

    private void startConversation() {
        if (running) { sendSpeechStart(); return; }
        running = true;
        retry = 0;
        String key = keyEdit.getText().toString().trim();
        getSharedPreferences("cfg", 0).edit().putString("key", key).commit();
        status.setText("已唤醒，监听中…");
        log("唤醒 -> 开始连续对话");
        sendSpeechStart();
    }

    private void stop() {
        running = false;
        ui.removeCallbacks(watchdog);
        Intent i = new Intent("com.efrobot.speech.action.SPEECH_STOP");
        i.setPackage(SPEECH_PKG);
        sendBroadcast(i);
        status.setText("待机");
        log("停止，回到待机");
    }

    private void sendSpeechStart() {
        try {
            ui.removeCallbacks(watchdog);
            ui.postDelayed(watchdog, 12000);
            Intent i = new Intent(ACTION_START);
            i.setPackage(SPEECH_PKG);
            i.putExtra("packageName", getPackageName());
            i.putExtra("isNeedASR", true);
            sendBroadcast(i);
            status.setText("监听中…");
            log("-> SPEECH_START");
        } catch (Throwable t) { log("SPEECH_START 失败: " + t); }
    }

    private void speak(String text) {
        try {
            JSONObject d = new JSONObject();
            d.put("content", text);
            Intent i = new Intent(ACTION_TTS);
            i.setPackage(SPEECH_PKG);
            i.putExtra("data", d.toString());
            sendBroadcast(i);
            log("TTS -> " + text);
        } catch (Throwable t) { log("TTS 失败: " + t); }
    }

    private void onRecognized(final String text) {
        if (busy) { log("忙，忽略识别: " + text); return; }
        busy = true;
        retry = 0;
        ui.removeCallbacks(watchdog);
        status.setText("识别: " + text);
        log("ASR: " + text);
        new Thread(new Runnable() { public void run() {
            String reply;
            try {
                reply = askDeepSeek(text);
            } catch (Throwable t) {
                reply = "";
                final String err = t.toString();
                ui.post(new Runnable() { public void run() { log("DeepSeek 错误: " + err); } });
            }
            final String r = (reply == null || reply.length() == 0)
                    ? "网络或接口出错，请检查 API Key 和网络。"
                    : reply;
            ui.post(new Runnable() { public void run() {
                status.setText("回复: " + r);
                log("DeepSeek: " + r);
                speak(r);
                busy = false;
                if (running) {
                    long delay = 1500 + Math.min(6000, r.length() * 150);
                    ui.postDelayed(new Runnable() { public void run() {
                        if (running && !busy) sendSpeechStart();
                    }}, delay);
                }
            }});
        }}).start();
    }

    private String askDeepSeek(String userText) throws Exception {
        String key = keyEdit.getText().toString().trim();
        if (key.length() == 0) return "还没有填 DeepSeek API Key。";

        JSONArray msgs = new JSONArray();
        JSONObject sys = new JSONObject();
        sys.put("role", "system");
        sys.put("content", "你是服务机器人“小胖”的对话助手。回答简短、口语化，适合直接语音播报，不超过80字。");
        msgs.put(sys);
        for (JSONObject h : history) msgs.put(h);
        JSONObject u = new JSONObject();
        u.put("role", "user");
        u.put("content", userText);
        msgs.put(u);

        JSONObject body = new JSONObject();
        body.put("model", "deepseek-chat");
        body.put("messages", msgs);
        body.put("stream", false);
        body.put("max_tokens", 256);
        body.put("temperature", 0.7);

        byte[] payload = body.toString().getBytes("UTF-8");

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

        URL url = new URL("https://api.deepseek.com/chat/completions");
        HttpsURLConnection c = (HttpsURLConnection) url.openConnection();
        c.setSSLSocketFactory(ctx.getSocketFactory());
        c.setRequestMethod("POST");
        c.setRequestProperty("Content-Type", "application/json; charset=utf-8");
        c.setRequestProperty("Authorization", "Bearer " + key);
        c.setConnectTimeout(15000);
        c.setReadTimeout(60000);
        c.setDoOutput(true);
        OutputStream os = c.getOutputStream();
        os.write(payload);
        os.flush();
        os.close();

        int code = c.getResponseCode();
        InputStream is = (code >= 200 && code < 300) ? c.getInputStream() : c.getErrorStream();
        String resp = readAll(is);
        log("HTTP " + code + " " + (resp.length() > 200 ? resp.substring(0, 200) : resp));
        if (code < 200 || code >= 300)
            return "接口返回 HTTP " + code + "，请检查 API Key 或稍后再试。";

        JSONObject o = new JSONObject(resp);
        String content = o.getJSONArray("choices").getJSONObject(0)
                .getJSONObject("message").getString("content");
        content = content.replace("\n", " ").trim();

        JSONObject hu = new JSONObject();
        hu.put("role", "user"); hu.put("content", userText);
        JSONObject ha = new JSONObject();
        ha.put("role", "assistant"); ha.put("content", content);
        history.add(hu);
        history.add(ha);
        while (history.size() > 12) history.remove(0);
        return content;
    }

    private String readAll(InputStream is) throws Exception {
        if (is == null) return "";
        BufferedReader r = new BufferedReader(new InputStreamReader(is, "UTF-8"));
        StringBuilder sb = new StringBuilder();
        String line;
        while ((line = r.readLine()) != null) sb.append(line).append('\n');
        r.close();
        return sb.toString().trim();
    }

    private void initSdk() {
        try {
            DexClassLoader cl = new DexClassLoader("/system/app/robot-test-sdk.apk",
                    getDir("dex", 0).getAbsolutePath(), null, getClassLoader());
            rmClass = cl.loadClass("com.efrobot.library.RobotManager");
            mgr = rmClass.getMethod("getInstance", Context.class).invoke(null, this);
            Class<?> rs = cl.loadClass("com.efrobot.library.RobotState");
            log("HEADKEY constants AWAKEN=" + rs.getField("HEADKEY_STATE_AWAKEN").getInt(null)
                    + " STOP=" + rs.getField("HEADKEY_STATE_STOP").getInt(null)
                    + " UP=" + rs.getField("HEADKEY_STATE_UP").getInt(null));
            new Thread(new Runnable() { public void run() {
                int last = -99999;
                while (true) {
                    try {
                        int k = (Integer) rmClass.getMethod("getHeadKeyState").invoke(mgr);
                        if (k != last) { log("HEADKEY " + last + " -> " + k); last = k; }
                        if (k == 1) {
                            ui.post(new Runnable() { public void run() {
                                if (!running) startConversation(); else sendSpeechStart();
                            }});
                        }
                    } catch (Throwable t) { }
                    try { Thread.sleep(60); } catch (Throwable t) { }
                }
            }}).start();
        } catch (Throwable t) { log("SDK init fail: " + t); }
    }

    private void log(final String s) {
        Log.i(TAG, s);
        try {
            java.io.FileWriter fw = new java.io.FileWriter("/sdcard/dsvoice.log", true);
            fw.write(s + "\n");
            fw.close();
        } catch (Throwable t) {}
        runOnUiThread(new Runnable() { public void run() {
            logBuf.append(s).append("\n\n");
            logView.setText(logBuf.toString());
            int scroll = logView.getLayout() == null ? 0
                    : logView.getLayout().getLineTop(logView.getLineCount()) - logView.getHeight();
            if (scroll > 0) logView.scrollTo(0, scroll);
        }});
    }

    @Override protected void onDestroy() {
        running = false;
        try { unregisterReceiver(rx); } catch (Throwable t) {}
        super.onDestroy();
    }
}
