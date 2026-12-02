package com.dsh.ai;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.UnsupportedEncodingException;
import java.net.HttpURLConnection;
import java.net.URL;
import java.net.URLEncoder;
import java.util.ArrayList;
import java.util.List;

/**
 * 聯網搜索客戶端：調內網搜索服務（默認 http://192.168.22.88:8001/v1/search）。
 *
 * 只用 HttpURLConnection + org.json，不引第三方庫；Android 4.4 可用。
 * 服務返回：
 *   {"ok":true,"engine":"bing","results":[{"title":"","url":"","snippet":"","content":""}]}
 */
public final class WebSearch {

    public static final String DEFAULT_ENDPOINT = "http://192.168.22.88:8001/v1/search";

    /** 一條搜索結果。 */
    public static class Item {
        public String title = "";
        public String url = "";
        public String snippet = "";
        public String content = "";

        public String source() {
            String host = host(url);
            return title.length() > 0 ? title : host;
        }
    }

    private WebSearch() { }

    /* ---------------- 檢索判斷 ---------------- */

    private static final String[] RECENCY_WORDS = {
            "今天", "今日", "現在", "现在", "目前", "最近", "最新", "新聞", "新闻",
            "天氣", "天气", "氣溫", "气温", "幾度", "几度", "匯率", "汇率",
            "股價", "股价", "油價", "油价", "價格", "价格", "多少錢", "多少钱",
            "比分", "賽程", "赛程", "開盤", "开盘", "收盤", "收盘", "發布", "发布",
            "上市", "剛剛", "刚刚", "剛才", "刚才", "實時", "实时", "現價", "现价",
            "查一下", "查查", "搜一下", "搜索", "聯網", "联网", "上網", "上网",
            "百度", "谷歌", "google", "2025", "2026", "幾點", "几点", "幾號", "几号"
    };

    private static final String[] QUESTION_WORDS = {
            "什麼", "什么", "誰", "谁", "哪裡", "哪里", "哪個", "哪个", "多少", "幾", "几",
            "怎麼", "怎么", "如何", "為什麼", "为什么", "是不是", "有沒有", "有没有"
    };

    /**
     * 自動模式：判斷這句話是否值得聯網。
     * 時間敏感/新聞類關鍵詞直接搜；一般問句只要不是寒暄也搜。
     */
    public static boolean needsSearch(String text) {
        if (text == null) return false;
        String t = text.trim();
        if (t.length() == 0) return false;
        String low = t.toLowerCase();
        for (String k : RECENCY_WORDS) {
            if (low.contains(k)) return true;
        }
        if (t.length() < 5) return false;
        for (String k : QUESTION_WORDS) {
            if (t.contains(k)) return true;
        }
        return false;
    }

    /** LLM 改寫失敗時的兜底：去掉口語詞、中文之間的空格。 */
    public static String fallbackQuery(String text) {
        if (text == null) return "";
        String q = text.trim();
        String[] filler = {"請問", "请问", "幫我", "帮我", "查一下", "查一查", "搜一下", "搜索一下",
                "你知道", "你能", "能不能", "可以幫我", "可以帮我", "告訴我", "告诉我", "一下",
                "嗎", "吗", "呢", "吧"};
        for (String f : filler) q = q.replace(f, "");
        q = q.replaceAll("(?<=[\\u4e00-\\u9fff])\\s+(?=[\\u4e00-\\u9fff])", "");
        q = q.replaceAll("\\s{2,}", " ").trim();
        q = q.replaceAll("^[，,。.！!？?、：:]+|[，,。.！!？?、：:]+$", "");
        return q;
    }

    /* ---------------- 調服務 ---------------- */

    public static List<Item> query(String endpoint, String q, int n, boolean deep, int timeoutMs)
            throws Exception {
        List<Item> out = new ArrayList<Item>();
        if (endpoint == null || endpoint.trim().length() == 0) return out;
        String base = endpoint.trim();
        StringBuilder urlSb = new StringBuilder(base);
        urlSb.append(base.indexOf('?') >= 0 ? '&' : '?');
        urlSb.append("q=").append(enc(q));
        urlSb.append("&n=").append(n);
        urlSb.append("&deep=").append(deep ? 1 : 0);

        HttpURLConnection c = (HttpURLConnection) new URL(urlSb.toString()).openConnection();
        c.setRequestMethod("GET");
        c.setRequestProperty("Accept", "application/json");
        c.setConnectTimeout(Math.min(5000, timeoutMs));
        c.setReadTimeout(timeoutMs);
        int code = c.getResponseCode();
        String resp = readAll(code >= 200 && code < 300 ? c.getInputStream() : c.getErrorStream());
        if (code < 200 || code >= 300) throw new RuntimeException("搜索服務 HTTP " + code);
        JSONObject o = new JSONObject(resp);
        JSONArray arr = o.optJSONArray("results");
        if (arr == null) return out;
        for (int i = 0; i < arr.length(); i++) {
            JSONObject r = arr.optJSONObject(i);
            if (r == null) continue;
            Item it = new Item();
            it.title = clean(r.optString("title", ""));
            it.url = r.optString("url", "");
            it.snippet = clean(r.optString("snippet", ""));
            it.content = clean(r.optString("content", ""));
            if (it.url.length() == 0) continue;
            if (it.title.length() == 0 && it.snippet.length() == 0) continue;
            out.add(it);
        }
        return out;
    }

    /* ---------------- 提示詞 ---------------- */

    /**
     * 把結果拼成給模型的參考資料塊。控制總長度，避免占滿上下文。
     */
    public static String buildContext(List<Item> items, String query) {
        if (items == null || items.isEmpty()) return "";
        StringBuilder sb = new StringBuilder();
        sb.append("（這是針對「").append(query).append("」的聯網搜索結果）\n");
        int total = 0;
        int idx = 0;
        for (Item it : items) {
            if (idx >= 5 || total > 2400) break;
            String body = it.content.length() > 40 ? it.content : it.snippet;
            if (body.length() < 20) continue;
            if (body.length() > 700) body = body.substring(0, 700) + "…";
            idx++;
            String block = "[" + idx + "] " + it.title + "\n" + body + "\n\n";
            sb.append(block);
            total += block.length();
        }
        if (idx == 0) return "";
        return sb.toString();
    }

    /** 氣泡裡展示的來源（單行：來源：a.com · b.com · c.com）。 */
    public static String buildSources(List<Item> items, int max) {
        if (items == null || items.isEmpty()) return "";
        StringBuilder sb = new StringBuilder();
        int idx = 0;
        for (Item it : items) {
            String host = host(it.url);
            if (host.length() == 0) continue;
            if (sb.indexOf(host) >= 0) continue;
            if (idx >= max) break;
            idx++;
            if (sb.length() > 0) sb.append(" · ");
            sb.append(host);
        }
        return sb.toString();
    }

    /** 供 TTS 朗讀：去掉 [1] 這類引用標記。 */
    public static String speakable(String text) {
        if (text == null) return "";
        return text.replaceAll("\\s*\\[\\d+\\]", "").replaceAll("\\s*【[^】]{0,12}】", "").trim();
    }

    /* ---------------- 工具 ---------------- */

    private static String enc(String s) {
        try {
            return URLEncoder.encode(s == null ? "" : s, "UTF-8");
        } catch (UnsupportedEncodingException e) {
            return s;
        }
    }

    private static String clean(String s) {
        if (s == null) return "";
        return s.replace('\u0000', ' ').replaceAll("\\s+", " ").trim();
    }

    private static String host(String url) {
        try {
            String h = new URL(url).getHost();
            if (h == null) return "";
            return h.startsWith("www.") ? h.substring(4) : h;
        } catch (Exception e) {
            return "";
        }
    }

    private static String readAll(InputStream is) throws Exception {
        if (is == null) return "";
        BufferedReader r = new BufferedReader(new InputStreamReader(is, "UTF-8"));
        StringBuilder sb = new StringBuilder();
        char[] buf = new char[4096];
        int n;
        while ((n = r.read(buf)) > 0) sb.append(buf, 0, n);
        r.close();
        return sb.toString().trim();
    }
}
