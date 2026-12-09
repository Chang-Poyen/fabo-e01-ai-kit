package com.dsh.ai;

import android.media.AudioFormat;
import android.media.AudioRecord;
import android.media.MediaRecorder;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.InputStream;
import java.util.ArrayDeque;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.LinkedBlockingQueue;

/**
 * 本地唤醒词监听：默认「小胖小胖」（可在设置里改）。
 *
 * 链路：AudioRecord 16k/mono/PCM16 持续录音 → 能量 VAD 切句 →
 *       复用 App 已有的 whisper 兼容 ASR（{@link Transcriber}）→
 *       命中唤醒词 → 继续收一句命令 → 把 PCM 交给 {@link Listener#onCommand}。
 *
 * 线程模型（重要）：
 *   采集线程是唯一改状态机的线程；ASR 只在后台线程跑，结果通过
 *   {@link #verdicts} 队列回到采集线程再应用，避免跨线程改 state 把句子切坏。
 */
public final class WakeWord {

    /** 把 PCM 转成文字（复用 MainActivity.asr）。 */
    public interface Transcriber {
        String transcribe(byte[] pcm) throws Exception;
    }

    /** 主界面忙碌状态（录音中 / 思考中 / 正在放 TTS / 不可见）。 */
    public interface Busy {
        boolean busyNow();
    }

    public interface Listener {
        /** 命中唤醒词；tail 是同一句里唤醒词后面的文字，可能为空。 */
        void onWake(String tailText);
        /** 唤醒后录到的一句命令音频（16k/mono/PCM16）。 */
        void onCommand(byte[] pcm);
        void onLog(String s);
    }

    private static final int RATE = 16000;
    private static final int FRAME = 320;          // 20 ms
    private static final int PRE_FRAMES = 10;      // 200 ms 预卷，防止吃掉第一个字
    private static final int ONSET_FRAMES = 3;     // 连续 3 帧算开口

    private static final int WAKE_SIL = 30;        // 唤醒句尾静音 600 ms
    private static final int WAKE_MAX = 150;       // 唤醒句最长 3 s
    private static final int CMD_SIL = 50;         // 命令句尾静音 1000 ms
    private static final int CMD_MAX = 400;        // 命令句最长 8 s
    private static final int CMD_IDLE_MAX = 250;   // 唤醒后 5 s 没开口就放弃
    private static final int VERDICT_WAIT = 6000;  // 等 ASR 判决最多 6 s

    private static final int IDLE = 0, WAKE_SEG = 1, CMD_SEG = 2, WAIT = 3;

    private final String phrase;
    private final String phraseNorm;
    private final Transcriber transcriber;
    private final Busy busy;
    private final Listener listener;

    private volatile boolean running = false;
    private volatile long pausedUntil = 0;
    private volatile long resumeAt = 0;
    private volatile boolean listenCmd = false;   // 播完「我在」后，直接收下一句命令

    private Thread thread;
    private AudioRecord rec;
    private final Object recLock = new Object();

    /* 采集线程私有 */
    private int state = IDLE;
    private int gen = 0;                 // 当前唤醒句代号
    private long waitUntil = 0;
    private final ArrayDeque<short[]> pre = new ArrayDeque<short[]>();
    private ByteArrayOutputStream seg = new ByteArrayOutputStream();
    private int segFrames = 0, silence = 0, onset = 0;
    private boolean sawSpeech = false;
    private double noise = 320;
    private byte[] pendingCmd = null;    // 命令段录完，等唤醒判决
    private int wakeHitGen = -1;          // 哪一轮已经判定「命中且没有尾巴」
    private byte[] carry = null;         // 短片段拼接
    private long carryAt = 0;

    /** ASR 结果 */
    private static final class Verdict {
        final int gen;
        final String text;
        final String tail;               // null = 没命中
        Verdict(int gen, String text, String tail) { this.gen = gen; this.text = text; this.tail = tail; }
    }

    private final LinkedBlockingQueue<Verdict> verdicts = new LinkedBlockingQueue<Verdict>();
    private final ExecutorService asrExec = Executors.newSingleThreadExecutor();

    public WakeWord(String phrase, Transcriber transcriber, Busy busy, Listener listener) {
        String p = (phrase == null || phrase.trim().length() == 0) ? "小胖小胖" : phrase.trim();
        this.phrase = p;
        this.phraseNorm = norm(p);
        this.transcriber = transcriber;
        this.busy = busy;
        this.listener = listener;
    }

    public String phrase() { return phrase; }

    public void start() {
        if (running) return;
        running = true;
        thread = new Thread(new Runnable() { public void run() { loop(); } }, "wake-word");
        thread.setDaemon(true);
        thread.start();
    }

    public void stop() {
        running = false;
        closeRec();
        asrExec.shutdownNow();
        state = IDLE;
    }

    /** 临时让出麦克风（PTT 开始前调用，同步关掉 AudioRecord；2.5s 后自动恢复）。 */
    public void pauseNow() {
        pausedUntil = System.currentTimeMillis() + 2500;
        closeRec();
    }

    public void resume() {
        pausedUntil = 0;
        resumeAt = System.currentTimeMillis() + 600;   // 刚放完音，留点余音
    }

    /** 播完唤醒应答后调用：下一句直接当命令收，不用再说一遍唤醒词。 */
    public void listenCommand() {
        listenCmd = true;
        pausedUntil = 0;
        resumeAt = System.currentTimeMillis() + 250;   // 只留一点喇叭余音
    }

    private boolean paused() { return System.currentTimeMillis() < pausedUntil; }

    public boolean isRunning() { return running && !paused(); }

    /* ------------------------------------------------------------ 录音循环 */

    private void loop() {
        while (running) {
            try {
                Verdict v = verdicts.poll();
                while (v != null) {
                    applyVerdict(v);
                    v = verdicts.poll();
                }

                if (paused() || busy.busyNow() || System.currentTimeMillis() < resumeAt) {
                    closeRec();
                    resetSeg();
                    pendingCmd = null;
                    state = IDLE;
                    sleep(60);
                    continue;
                }
                if (listenCmd) {
                    listenCmd = false;
                    if (state == IDLE) {
                        log0("WAKE listen cmd");
                        beginCmdSeg();          // 直接开始收命令
                        wakeHitGen = gen;
                    }
                }
                if (state == WAIT && System.currentTimeMillis() > waitUntil) {
                    log0("WAKE verdict timeout gen=" + gen);
                    resetSeg();
                    pendingCmd = null;
                    state = IDLE;
                }
                if (rec == null && !openRec()) {
                    sleep(500);
                    continue;
                }
                short[] buf = new short[FRAME];
                int n;
                try {
                    n = rec.read(buf, 0, FRAME);
                } catch (Throwable t) {
                    closeRec();
                    sleep(100);
                    continue;
                }
                if (n <= 0) {
                    sleep(10);
                    continue;
                }
                onFrame(buf, n);
            } catch (Throwable t) {
                log0("WAKE loop err " + t);
                closeRec();
                sleep(300);
            }
        }
        closeRec();
    }

    private boolean openRec() {
        synchronized (recLock) {
            if (rec != null) return true;
            try {
                int min = AudioRecord.getMinBufferSize(RATE,
                        AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT);
                int bufSize = Math.max(min, FRAME * 2 * 6);
                AudioRecord r = new AudioRecord(MediaRecorder.AudioSource.MIC, RATE,
                        AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, bufSize);
                if (r.getState() != AudioRecord.STATE_INITIALIZED) {
                    try { r.release(); } catch (Throwable ignored) { }
                    log0("WAKE mic busy");
                    return false;
                }
                r.startRecording();
                rec = r;
                log0("WAKE mic open");
                return true;
            } catch (Throwable t) {
                log0("WAKE mic fail " + t);
                return false;
            }
        }
    }

    private void closeRec() {
        synchronized (recLock) {
            if (rec == null) return;
            try { rec.stop(); } catch (Throwable ignored) { }
            try { rec.release(); } catch (Throwable ignored) { }
            rec = null;
        }
    }

    /* ------------------------------------------------------------ 状态机（只在采集线程） */

    private void onFrame(short[] buf, int n) {
        double r = rms(buf, n);
        boolean speech = r > Math.max(noise * 2.2, 380);
        if (speech) noise = noise + (r - noise) * 0.0005;
        else noise = noise + (r - noise) * 0.02;
        if (noise < 40) noise = 40;

        switch (state) {
            case IDLE:
                pushPre(buf, n);
                onset = speech ? onset + 1 : 0;
                if (onset >= ONSET_FRAMES) {
                    log0("WAKE onset rms=" + (int) r + " noise=" + (int) noise);
                    beginWakeSeg();
                }
                break;
            case WAKE_SEG:
                append(buf, n);
                segFrames++;
                if (speech) silence = 0; else silence++;
                if (silence >= WAKE_SIL || segFrames >= WAKE_MAX) endWakeSeg();
                break;
            case CMD_SEG:
                append(buf, n);
                segFrames++;
                if (speech) { silence = 0; sawSpeech = true; } else silence++;
                if ((sawSpeech && silence >= CMD_SIL) || segFrames >= CMD_MAX
                        || (!sawSpeech && segFrames >= CMD_IDLE_MAX)) endCmdSeg();
                break;
            case WAIT:
                break;
        }
    }

    private void beginWakeSeg() {
        gen++;
        wakeHitGen = -1;
        resetSeg();
        byte[] c = carry;
        if (c != null && System.currentTimeMillis() - carryAt < 1800) {
            seg.write(c, 0, c.length);
            segFrames += c.length / 32;
            carry = null;
            log0("WAKE carry " + (c.length / 32) + "ms");
        }
        for (short[] f : pre) append(f, f.length);
        pre.clear();
        state = WAKE_SEG;
        silence = 0;
        onset = 0;
    }

    private void endWakeSeg() {
        int ms = segFrames * 20;              // 必须在 flushSeg() 之前取
        byte[] pcm = flushSeg();
        if (ms < 300) {
            state = IDLE;
            return;
        }
        final int g = gen;
        log0("WAKE seg " + ms + "ms gen=" + g);
        asrExec.execute(new Runnable() {
            public void run() { transcribeForWake(pcm, ms, g); }
        });
        // 判决没回来之前就先接着收「唤醒词后面的命令」，命中就直接用
        beginCmdSeg();
        waitUntil = System.currentTimeMillis() + VERDICT_WAIT;
    }

    private void beginCmdSeg() {
        resetSeg();
        pendingCmd = null;
        state = CMD_SEG;
        silence = 0;
        sawSpeech = false;
    }

    private void endCmdSeg() {
        int ms = segFrames * 20;
        boolean sp = sawSpeech;           // flushSeg() 会把 sawSpeech 清零
        byte[] pcm = flushSeg();
        if (sp && ms >= 300) {
            pendingCmd = pcm;
            log0("WAKE cmd seg " + ms + "ms");
        } else {
            log0("WAKE cmd none (" + ms + "ms)");
        }
        if (wakeHitGen == gen) {
            // 唤醒判决早就到了（命中、没尾巴），命令一录完就直接送对话
            dispatchCmd();
            return;
        }
        state = WAIT;
        waitUntil = System.currentTimeMillis() + VERDICT_WAIT;
    }

    /* ------------------------------------------------------------ ASR → 判决 → 采集线程应用 */

    private void transcribeForWake(byte[] pcm, int ms, int g) {
        String text;
        try {
            text = transcriber.transcribe(pcm);
        } catch (Throwable t) {
            log0("WAKE asr fail " + t);
            verdicts.offer(new Verdict(g, "", null));
            return;
        }
        if (text == null) text = "";
        String tail = matchTail(norm(text));
        log0("WAKE hear " + ms + "ms '" + text + "' gen=" + g
                + (tail != null ? (" HIT tail='" + tail + "'") : " miss"));
        verdicts.offer(new Verdict(g, text, tail));
    }

    private void applyVerdict(Verdict v) {
        if (v.gen != gen) {
            log0("WAKE stale verdict gen=" + v.gen + "/" + gen);
            return;
        }
        if (v.tail == null) {
            resetSeg();
            pendingCmd = null;
            state = IDLE;
            return;
        }
        listener.onWake(v.tail);
        if (v.tail.length() > 0) {          // 「小胖小胖，往前走」一句说完
            resetSeg();
            pendingCmd = null;
            state = IDLE;
            return;
        }
        wakeHitGen = v.gen;
        if (pendingCmd != null) {           // 命令已经录好了
            dispatchCmd();
        } else {
            state = CMD_SEG;                // 还在收命令
        }
    }

    private void dispatchCmd() {
        byte[] cmd = pendingCmd;
        pendingCmd = null;
        state = IDLE;
        if (cmd != null && cmd.length > 64) {
            log0("WAKE cmd bytes=" + cmd.length);
            listener.onCommand(cmd);
        } else {
            log0("WAKE no command");
        }
    }

    /* ------------------------------------------------------------ 调试入口 */

    /** 调试：把一段 PCM 当成唤醒句跑一遍（不占麦克风、不改状态）。 */
    public void testPcm(final byte[] pcm) {
        if (pcm == null || pcm.length < 3200) {
            log0("WAKE test too short");
            return;
        }
        final int ms = pcm.length / 32;
        log0("WAKE test " + ms + "ms");
        asrExec.execute(new Runnable() { public void run() {
            String text;
            try {
                text = transcriber.transcribe(pcm);
            } catch (Throwable t) {
                log0("WAKE test asr fail " + t);
                return;
            }
            String tail = matchTail(norm(text));
            log0("WAKE test hear '" + text + "'"
                    + (tail != null ? (" HIT tail='" + tail + "'") : " miss"));
            if (tail != null && tail.length() > 0) listener.onWake(tail);
        }});
    }

    /** 调试：读一个 wav 文件（跳过 RIFF 头）送进 testPcm。 */
    public void testWav(String path) {
        try {
            byte[] all = readFile(new File(path));
            int off = 12;
            if (all.length > 12 && all[0] == 'R' && all[1] == 'I' && all[2] == 'F' && all[3] == 'F') {
                off = 12;
                while (off + 8 <= all.length) {
                    int size = (all[off + 4] & 0xff) | ((all[off + 5] & 0xff) << 8)
                            | ((all[off + 6] & 0xff) << 16) | ((all[off + 7] & 0xff) << 24);
                    boolean data = all[off] == 'd' && all[off + 1] == 'a'
                            && all[off + 2] == 't' && all[off + 3] == 'a';
                    off += 8;
                    if (data) break;
                    if (size <= 0) break;
                    off += size + (size & 1);
                }
            }
            int len = all.length - off;
            if (len <= 0) { log0("WAKE wav empty " + path); return; }
            byte[] pcm = new byte[len];
            System.arraycopy(all, off, pcm, 0, len);
            testPcm(pcm);
        } catch (Throwable t) {
            log0("WAKE wav fail " + t);
        }
    }

    /* ------------------------------------------------------------ 工具 */

    private void pushPre(short[] b, int n) {
        short[] c = new short[n];
        System.arraycopy(b, 0, c, 0, n);
        pre.offerLast(c);
        while (pre.size() > PRE_FRAMES) pre.pollFirst();
    }

    private void append(short[] b, int n) {
        for (int i = 0; i < n; i++) {
            seg.write(b[i] & 0xff);
            seg.write((b[i] >> 8) & 0xff);
        }
    }

    private byte[] flushSeg() {
        byte[] out = seg.toByteArray();
        resetSeg();
        return out;
    }

    private void resetSeg() {
        seg = new ByteArrayOutputStream();
        segFrames = 0;
        silence = 0;
        sawSpeech = false;
    }

    private static double rms(short[] b, int n) {
        if (n <= 0) return 0;
        double s = 0;
        for (int i = 0; i < n; i++) {
            double v = b[i];
            s += v * v;
        }
        return Math.sqrt(s / n);
    }

    /** 归一化：只留字母/数字（中文算字母），去空白和标点，转小写。 */
    private static String norm(String s) {
        if (s == null) return "";
        StringBuilder b = new StringBuilder(s.length());
        for (int i = 0; i < s.length(); i++) {
            char c = s.charAt(i);
            if (!Character.isLetterOrDigit(c)) continue;
            b.append(Character.toLowerCase(c));
        }
        return b.toString();
    }

    /** 命中返回唤醒词后面的内容（可能是空串），未命中返回 null。 */
    private String matchTail(String ntext) {
        String p = phraseNorm;
        if (p.length() == 0) return null;
        int idx = ntext.indexOf(p);
        if (idx < 0) return null;
        if (idx > 4) return null;                 // 「嗨/嘿」之类的前缀最多 4 个字
        String tail = ntext.substring(idx + p.length());
        while (tail.startsWith(p)) tail = tail.substring(p.length());
        return tail;
    }

    private static byte[] readFile(File f) throws Exception {
        InputStream in = new FileInputStream(f);
        try {
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] buf = new byte[8192];
            int n;
            while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
            return out.toByteArray();
        } finally {
            try { in.close(); } catch (Throwable ignored) { }
        }
    }

    private static void sleep(long ms) {
        try { Thread.sleep(ms); } catch (InterruptedException ignored) { }
    }

    private void log0(String s) {
        if (listener != null) listener.onLog(s);
    }
}
