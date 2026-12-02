# Mesl 熱點透明代理 — 最終部署說明（app-free + zashboard）

**裝置**：`192.168.43.1:5555`｜`ums9158_1h10_cmcc` / `E5` / Android 13 / Magisk root
**熱點**：`BugAP_2333` / WPA2 / `Aa114514` / 192.168.43.1/24 / **國碼 TW** / 5180 MHz 160 MHz
**內核**：Mihomo Meta **v1.19.27**（`/data/adb/box/bin/mihomo`，以 root 執行）
**面板**：`http://192.168.43.1:9090/ui/`（zashboard）
**部署日期**：2026-11-27

---

## 一、成果

熱點上任何裝置連上 Wi-Fi 就直接走代理，**零設定**；**官方 app 完全不參與**。
開機到全鏈路就緒：**12 秒**。

```
TCP 出口 IP : 60.71.215.31        （🇯🇵 日本 12 家宽 Softbank）
DNS         : 198.18.0.22         （fake-IP）
baidu       : 200                 （GEOIP,CN → DIRECT）
youtube     : 200
UDP (NTP)   : 48 bytes            （UDP 全代理，雙向通）
zashboard   : 200
熱點國碼     : TW                  （5180 MHz / 160 MHz / 11ac）
app VPN     : 未連線              （tun0 不存在）
```

---

## 二、架構

```
 熱點客戶端 (192.168.43.x)
        │
        ▼ wlan0
 ┌────────────────────────────────────────────────┐
 │ nat PREROUTING  MESL_TP                         │
 │   UDP/TCP :53 → REDIRECT :1054  (fake-IP DNS)   │
 │   LAN/私網   → RETURN  (保 adb / 投屏)           │
 │   其他 TCP   → REDIRECT :7892                   │
 ├────────────────────────────────────────────────┤
 │ mangle PREROUTING  MESL_TP_U                    │
 │   其他 UDP   → TPROXY :7893                     │
 └────────────────────────────────────────────────┘
        │
        ▼
 自己的內核 mihomo v1.19.27（root, CAP_NET_ADMIN）
   ├ proxies  172 個 anytls 節點   ← 從 Mesl 訂閱提取
   ├ rules    3651 條              ← 從 Mesl 訂閱提取
   ├ dns      fake-IP + DoH        ← 從 Mesl 訂閱提取
   └ panel    0.0.0.0:9090/ui      ← zashboard
        │
        ├ DIRECT ──→ sipa_eth0（中國移動 5G）
        └ Proxy  ──→ 60.71.215.31（JP SoftBank）
```

**Mesl 官方 app 已從執行路徑完全移除。** 它只剩下一個用途：偶爾跑一下更新訂閱清單。

---

## 三、關於「專有 DNS」——這是你問到的關鍵

它的 config 裡有三層 DNS，全部原封不動搬到我們的內核：

| 欄位 | 值 | 作用 |
|---|---|---|
| `default-nameserver` | `223.5.5.5` `119.29.29.29` `114.114.114.114` | 用國內純 DNS 解析 DoH 伺服器本身的域名（bootstrap） |
| **`proxy-server-nameserver`** | **`https://doh.pub/dns-query`**<br>**`https://dns.alidns.com/dns-query`** | **解析節點域名**（`fo-511.911-gt2-rs.com` 之類）。走國內 DoH，境外 DNS 會被污染 |
| `nameserver` | `https://1.1.1.1/dns-query`<br>`https://8.8.8.8/dns-query` | 一般域名解析（fake-IP 池的上游） |
| `enhanced-mode` | `fake-ip`，`198.18.0.1/16` | 讓透明重定向能由 IP 反查域名 |

**這就是「不走它的 DNS 就不行」的真正原因**：節點域名必須用 `doh.pub` / `dns.alidns.com` 這種國內 DoH 解析，換成普通運營商 DNS 會被污染，節點連不上，整個代理就死。

所以 `gen_core.sh` **完全不碰 `dns` 區塊**，只覆蓋連接埠。

---

## 四、部署的檔案

```
/data/adb/service.d/99-mesl-autoproxy.sh   開機入口（Magisk late_start）
/data/adb/mesl-autoproxy/
├── boot.sh              4.1 KB  開機流程 + 常駐自我修復
├── gen_core.sh          1.9 KB  從 Mesl config 生成內核設定（保留 DNS）
├── core_ctl.sh          1.5 KB  內核 start/stop/restart/status
├── apply_selection.sh   1.5 KB  把你在 app 選的節點同步過來
├── mesl-tp.sh           5.0 KB  iptables 規則（apply/flush/status）
├── refresh.sh           2.0 KB  更新訂閱（短暫叫起 app 抓節點）
├── restart.sh            166 B  重啟看門狗
└── core/                 22 MB
    ├── config.yaml      464 KB  生成的內核設定
    ├── geoip.metadb     8.6 MB  GEOIP 規則用
    ├── ruleset/cn-domain.mrs   532 KB
    └── ui/              12 MB   zashboard 靜態檔
```

### 開機流程（實測 15 秒）

| 時間 | 動作 |
|---|---|
| +0s | `sys.boot_completed=1` |
| +0s | `persist.adb.tcp.port=5555`（保命，避免失聯） |
| +2s | `cmd wifi force-country-code enabled TW`（國碼，見下節） |
| +2s | `cmd wifi start-softap BugAP_2333 wpa2 … -b 5` |
| +6s | 熱點起來（192.168.43.1/24） |
| +6s | `gen_core.sh` → `core_ctl.sh restart` |
| +12s | 內核起來（7892 TCP / 7893 UDP / 1054 DNS） |
| +12s | `apply_selection.sh` 同步節點選擇 |
| +13s | `mesl-tp.sh apply` 套用 iptables |
| +15s | 進入 10 秒自我修復迴圈 |

### 熱點國碼：TW

原本是 `CN`（由驅動回報 `mCountryCodeFromDriverCN`）。已改成 **TW**。

```bash
su -c 'cmd wifi force-country-code enabled TW'
su -c 'cmd wifi get-country-code'        # → Wifi Country Code = TW
```

| 項目 | CN（原本） | TW（現在） |
|---|---|---|
| `mSoftApCountryCode` | CN | **TW** |
| 5GHz 可用通道 | 36 40 44 48 149 153 157 161 165 | **34** 36 40 44 48 149 153 157 161 165 |
| 熱點頻段 | 5180 MHz / 160 MHz / 11ac | 5180 MHz / 160 MHz / 11ac（不變） |

**三個要注意的點：**

1. **這是執行期覆寫，重開機就沒了** —— 所以 `boot.sh` 每次開機都會重下一次，而且**排在啟動熱點之前**。實測開機日誌：`16:44:06 country = TW` → `16:44:08 hotspot up (5G)`。

2. **改國碼會讓熱點重啟、並可能掉回 2.4GHz。** 我第一次改的時候它就跳到 `2472 MHz`（ch13），而 ch13 其實不在 TW 法規內。所以 `start-softap` 現在**強制 `-b 5`**，失敗才退回自動選頻。

3. **DFS 通道（52–144）沒有因此開放。** TW 法規允許，但這顆 Unisoc WCN 的驅動 capability 只報到上面那 9 個通道，`mCountryCodeFromDriver` 也跟著變 TW 了，通道清單卻沒增加 —— 這是硬體/NV 限制，改國碼解不開。

想換回 CN 或改別的國碼：

```bash
adb -s 192.168.43.1:5555 shell 'su -c "cmd wifi force-country-code enabled CN"'
# 永久生效：改 boot.sh 裡的 COUNTRY=TW
```

### 自我修復迴圈

| 狀況 | 動作 |
|---|---|
| 熱點掉了 | 重新 `start-softap`（失敗先關 STA 再試） |
| 內核掛了 | **先拆 iptables**（避免客戶端黑洞）→ 重啟內核 |
| iptables 不見 | 重新 `apply` |
| `config.yaml` 比內核設定新 | 自動重新生成 → 重載內核 → 重套規則 |

---

## 五、zashboard 面板

```
http://192.168.43.1:9090/ui/
```

- 由 mihomo 的 `external-ui` 直接服務（`external-ui: ui`），不佔額外埠
- `external-controller: 0.0.0.0:9090`，API 需要 secret：**`mesl-core-local`**
- 面板本身是靜態檔，任何人可開；改設定需要 secret
- 功能：看即時連線、切節點、改規則、測延遲、看流量

> **安全提醒**：9090 現在對 LAN 開放。熱點上的人可以打開面板 UI（讀不到資料，API 要 secret），但**知道 secret 就能完全控制你的代理**。如果熱點會給不信任的人用，把 `external-controller` 改回 `127.0.0.1:9090`，再用 `adb forward` 存取。

---

## 六、訂閱更新

平時**完全不需要**開 app。只有節點清單變了（訂閱到期、換套餐、節點下架）才需要：

```bash
adb -s 192.168.43.1:5555 shell 'su -c /data/adb/mesl-autoproxy/refresh.sh'
```

它會：拆規則 → 停內核 → 拉起 app 並點連線（抓訂閱）→ 斷線關 app → 重新生成設定 → 重啟內核 → 重套規則。

也可以手動：在裝置上開 app、連一次、斷開，看門狗會在 10 秒內偵測到 `config.yaml` 變新並自動重載。

---

## 七、日常操作

```bash
D=192.168.43.1:5555

# 狀態
adb -s $D shell 'su -c /data/adb/mesl-autoproxy/core_ctl.sh status'
adb -s $D shell 'su -c /data/adb/mesl-autoproxy/mesl-tp.sh status'
adb -s $D shell 'cat /data/local/tmp/mesl-autoproxy.log'

# 重啟內核（換節點後不必，面板直接切）
adb -s $D shell 'su -c /data/adb/mesl-autoproxy/core_ctl.sh restart'

# 暫時關掉透明代理（保留熱點）
adb -s $D shell 'su -c /data/adb/mesl-autoproxy/mesl-tp.sh flush'

# 重新套用
adb -s $D shell 'su -c /data/adb/mesl-autoproxy/mesl-tp.sh apply'

# 重啟看門狗
adb -s $D shell 'su -c /data/adb/mesl-autoproxy/restart.sh'
```

**完全停用開機自啟**
```bash
adb -s 192.168.43.1:5555 shell 'su -c "
  touch /data/adb/mesl-autoproxy/disabled
  pkill -f /data/adb/mesl-autoproxy/boot.sh
  /data/adb/mesl-autoproxy/mesl-tp.sh flush
  /data/adb/mesl-autoproxy/core_ctl.sh stop
"'
```
恢復：`rm /data/adb/mesl-autoproxy/disabled` 然後重開機。

**完全移除**
```bash
adb -s 192.168.43.1:5555 shell 'su -c "
  touch /data/adb/mesl-autoproxy/disabled
  pkill -f /data/adb/mesl-autoproxy/boot.sh
  /data/adb/mesl-autoproxy/mesl-tp.sh flush
  /data/adb/mesl-autoproxy/core_ctl.sh stop
  rm -rf /data/adb/mesl-autoproxy /data/adb/service.d/99-mesl-autoproxy.sh
"'
```

---

## 八、已知限制

1. **手機本身的流量沒有代理。** 現在只有熱點客戶端走代理；手機自己的 App 走直連。若要連手機一起代理，需要再加 `OUTPUT` 鏈的 REDIRECT/TPROXY（風險較高，未做）。
2. **只支援 arm64。** 內核是 android/arm64 執行檔。
3. **訂閱更新依賴官方 app。** 節點清單來自它產生的 `config.yaml`；不登入就無法續訂。
4. **`gen_core.sh` 假設 app 的 config 是 JSON。** 若它哪天改成純 YAML，`yq` 一樣能吃，語法不用改。
5. **面板對 LAN 開放**（見第五節安全提醒）。

---

## 九、為什麼當初「加不上 UDP」

原本以為是 app 的程式缺陷，逆向之後確認 **不是程式問題，是核心權限問題**：

- mihomo 的 UDP tproxy listener 需要 `IP_TRANSPARENT`，也就是 `CAP_NET_ADMIN`
- Android 的 app 進程從 zygote fork 出來，**沒有任何辦法取得 capability**（檔案 capability 對 zygote fork 無效，SELinux 也把 `untrusted_app` 的 `net_admin` 擋死）
- 所以 app 內的 mihomo 永遠只綁得起 TCP tproxy，UDP 綁不起來

**這就是為什麼「逆向改 APK」解不了這個問題** —— 缺的不是程式碼，是核心不給的權限。真正的解法是換一個以 root 執行的內核，也就是現在這套。
