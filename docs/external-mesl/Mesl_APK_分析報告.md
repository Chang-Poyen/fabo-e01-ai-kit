# Mesl.apk 靜態分析報告

**樣本**：`Mesl.apk`（73 MB / 76,359,734 bytes）
**SHA-256**：`717ced5356a09620344129e4081952cb3bc19da603427f321ea4d1ad9009e688`
**分析日期**：2026-11-27
**方法**：全靜態分析（jadx 1.5.1 + baksmali 級別反編譯、Dart AOT 字串萃取、ELF 節區/Go buildinfo 解析、APK Signing Block 解析）。未執行樣本。

---

## 一、TL;DR

| 問題 | 結論 |
|---|---|
| 有中國的監控軟體嗎？ | **沒有。** 找不到任何間諜軟體/監控 SDK/敏感權限組合。這是一支乾淨的 Clash 系代理客戶端。 |
| 能當透明代理嗎？ | **能，而且是完整 TUN 全域透明代理**（非 root 即可）。但有三個實質限制：**IPv6 不進隧道（會洩漏）**、**節點由訂閱決定（自訂伺服器只能當 landing node）**、**只支援 arm64**。 |
| 真正該擔心的是什麼？ | 不是本機監控，而是**營運方**：所有流量都經他們的節點，帳號制、閉源、可遠端下發設定。 |

---

## 二、這是什麼東西

| 項目 | 值 |
|---|---|
| 套件名 | `cloud.mesl.mesl_lite` |
| 版本 | 2.0.6（versionCode 23） |
| 簽章憑證 | 自簽 `CN=Mesl, OU=Mesl, O=Mesl, L=City, ST=State, C=CN` |
| 憑證指紋 | SHA-1 `DE:FA:A8:EA:86:A9:AA:9C:F7:87:4B:15:B6:35:E9:D1:BC:2C:2F:C5` |
| 憑證效期 | 2026-08-21 → 2054-01-06（SHA384withRSA / 2048-bit） |
| 簽章方案 | v1（JAR）+ **v2** + **v3** 皆存在（APK Signing Block ID `0x7109871a` / `0xf05368c0`） |
| minSdk / targetSdk | 24 / **36** |
| 架構 | **僅 `arm64-v8a`**（無 armeabi-v7a，32 位元機裝不上） |
| 框架 | Flutter 3.x（Dart AOT）+ 原生 Kotlin 外殼 |
| 核心 | **mihomo（Clash.Meta）**，`libclash.so` 42 MB |
| 品牌 | MESL（`assets/logo.png`） |
| 網域 | `meslapp.com`、`mesl.cloud`、`rlose.com`、`crisp.chat`（客服） |

**它是一支商業化「機場 / 訂閱制 VPN」客戶端**，市場面向中文用戶圈（在 locdd、miaoapi 等中文站有討論）。UI 全英文，Dart 快照內**沒有任何中文字串**。

### 底層核心身份確認（Go buildinfo）

從 `libclash.so` 解析出 `.go.buildinfo`：

```
go version: go1.26.2      GOOS=android  GOARCH=arm64  CGO_ENABLED=1
-buildmode=c-shared  -tags=with_gvisor  -ldflags="-w -s"
path  core
mod   core  (devel)
=>    github.com/metacubex/mihomo   ./Clash.Meta   (devel)
build vcs.revision=672eaccd35dcd84f7a0492638adc779a3fd97735
build vcs.time=2026-02-02T02:38:00Z
build vcs.modified=true
```

依賴清單**全部是 `github.com/metacubex/*` 正規模組**（sing-tun、sing-shadowsocks、sing-vmess、utls、gvisor、quic-go、wireguard-go、nftables…），沒有任何不明來源的第三方網路模組。

> **走過的冤枉路，特別記錄**：`in.mesl.cloud` 這個字串在 `libclash.so` 出現 **539 次**，第一眼看極像硬編碼 C2。追下去發現全部是編譯機路徑 `D:/desktop/in.mesl.cloud/FlClash/core/Clash.Meta/...`，屬 Go panic 表裡的檔案路徑字串。**誤報，非 C2。**

---

## 三、監控軟體檢查：逐項排查

### 3.1 權限（AndroidManifest 全量 11 個）

```
INTERNET, ACCESS_NETWORK_STATE, FOREGROUND_SERVICE,
FOREGROUND_SERVICE_SPECIAL_USE, POST_NOTIFICATIONS, RECEIVE_BOOT_COMPLETED,
QUERY_ALL_PACKAGES, REQUEST_INSTALL_PACKAGES, CAMERA,
USE_BIOMETRIC, USE_FINGERPRINT
```

**監控類權限全部為 0 次命中：**

| 權限 | 命中 | 權限 | 命中 |
|---|---|---|---|
| `RECORD_AUDIO` | 0 | `BIND_ACCESSIBILITY_SERVICE` | 0 |
| `ACCESS_FINE_LOCATION` | 0 | `BIND_NOTIFICATION_LISTENER_SERVICE` | 0 |
| `ACCESS_COARSE_LOCATION` | 0 | `BIND_DEVICE_ADMIN` | 0 |
| `READ_SMS` | 0 | `SYSTEM_ALERT_WINDOW` | 0 |
| `READ_CONTACTS` | 0 | `PACKAGE_USAGE_STATS` | 0 |
| `READ_CALL_LOG` | 0 | `CAPTURE_VIDEO_OUTPUT` | 0 |
| `READ_PHONE_STATE` | 0 | `MANAGE_EXTERNAL_STORAGE` | 0 |
| `READ_PHONE_NUMBERS` | 0 | `READ_EXTERNAL_STORAGE` | 0 |

三個「看起來敏感」的權限實際用途：

- **`QUERY_ALL_PACKAGES`** → 只為「分應用分流」列表。`MainActivity.listNetworkApps()` 只取 `package / label / system` 三個欄位，且**只回傳給 Flutter 本地渲染**，選擇結果存進 `SharedPreferences`（`State.java`），未見上傳。
- **`CAMERA`** → 掃描登入 QR / 訂閱 QR（`CameraQrScanner`）。
- **`RECEIVE_BOOT_COMPLETED`** → 宣告了但**沒有任何 receiver 使用它**（殘留權限，無自啟行為）。
- **`REQUEST_INSTALL_PACKAGES`** → 自更新。且更新有**簽章釘選**：`MainActivity.apkMatchesSelf()` 會比對新 APK 的套件名 + 憑證 SHA-256 必須與自己一致，否則回 `bad-package`。**這是正面的安全設計**（防降級/防替換）。

### 3.2 元件

Manifest 裡只有 3 個自家元件：

- `MainActivity`（Flutter 入口）
- `MeslVpnService`（`BIND_VPN_SERVICE`，`exported=false`，`foregroundServiceType=specialUse`，`PROPERTY_SPECIAL_USE_FGS_SUBTYPE="Network proxy VPN tunnel"`）
- `MeslTileService`（快捷開關磚）

其餘全是 androidx / GMS 標準元件。**沒有**無障礙服務、通知監聽、DeviceAdmin receiver、開機廣播 receiver、MediaProjection 服務、懸浮窗。

### 3.3 第三方 SDK

| 類別 | 結果 |
|---|---|
| 中國分析/推送 SDK（Umeng、極光 JPush、個推、Bugly、百度、騰訊、阿里、位元組、Sensors、GrowingIO…） | **全部 0** |
| 國際分析/歸因（Firebase、Crashlytics、Sentry、AppsFlyer、Adjust、Mixpanel、Amplitude、Segment、Datadog） | **全部 0** |
| Flutter 插件（`GeneratedPluginRegistrant`） | camerax、lifecycle、secure_storage、jni、jni_flutter、url_launcher、webview — **共 7 個，全是功能性的** |

Dex 裡 `Lcom/google/` 55 筆全部來自 androidx + `play-services-auth`（Google 登入 / passkey），`Lcom/follow/` 是 Clash 核心橋接，`Lcom/getkeepsafe/` 是 ReLinker（載入 .so）。

### 3.4 程式行為

- **無動態載入程式碼**：dex 內只有框架自帶 `PathClassLoader`，沒有 `DexClassLoader` / `InMemoryDexClassLoader` / `loadDex`。
- **原生庫載入**：`System.loadLibrary("core")` → `libcore.so` → `libclash.so`，走 ReLinker 從 APK 內解壓，**不從外部路徑載入**。
- **無內建 CA / 無 `network_security_config`**：App 不會 MITM 你自己的 TLS；targetSdk 36 亦不信任使用者安裝的 CA。
- **裝置資訊收集僅限**：`getprop ro.product.manufacturer` / `ro.product.model` 組合出 `deviceName`，配合 `deviceId` 用於「我的裝置 / 裝置信任」綁定（`/api/v1/access/device/trust`）。**這是訂閱制服務防帳號共享的標準做法，不是監控。**
- **診斷日誌有做脫敏**：字串 `For connection problems: copy and send to support. Contains no account, subscription or browsing data`，且程式內有 `LogScrub` 元件對日誌做清洗。
- **設定檔有回滾保護**：核心拒絕新設定時自動退回上次可用設定（`config.good.yaml`）。

### 3.5 加固手法

`res/` 下的資源全被改名成 `-8.xml`、`0K.xml`、`1C.9.png` 這種 1~2 字元名稱 → **AndResGuard 風格的資源混淆**（微信團隊那套工具，中文 App 圈很常見）。這只是壓縮體積 + 增加逆向難度，**不是殼、不是監控**。注意：**沒有** 360 加固 / 梆梆 / 愛加密 這類商業殼。

### 3.6 結論

**沒有任何中國監控軟體的特徵。** 沒有間諜 API、沒有監控 SDK、沒有殼、沒有二次載入、沒有敏感權限組合。它的行為與一支正常的訂閱制 Clash 客戶端完全一致。

**但以下是真話，不能只說好話：**

1. **它是閉源的商業服務**，營運方可遠端下發 `clientSettings`、推播節點與規則。程式碼裡確實看得到 `/api/v1/access/clientSettings`、`/api/v1/gateway/comm/config` 這類遠端設定端點。
2. **所有流量都經他們的節點**。這才是真正的監控面：節點營運方能看到你的 DNS、SNI、連線時間與流量特徵。TLS 內容他們看不到（App 沒裝自訂 CA），但**你在連誰，他們一清二楚**。
3. **自簽憑證用 `C=CN` + 佔位欄位 `L=City, ST=State`**，效期一路到 2054 年 —— 典型隨手生成的簽章金鑰，不具備任何組織身分保證。你無法用它驗證「這真的是 Mesl 官方發的」。
4. 帳號制 + 裝置綁定 → 你的帳號、付款資訊、裝置型號在他們手上。

> 一句話：**不是監控軟體，但一個代理服務本身就是一個天然的流量觀察點。** 信任問題從「App 會不會偷你資料」變成「你信不信這家公司」。

---

## 四、透明代理能力評估

### 4.1 核心：完整 TUN 實作 ✅

`MeslVpnService.startVpn()` 直接建立 `VpnService.Builder`，把 fd 交給 mihomo 的 gVisor 堆疊：

```java
builder.addAddress("172.19.0.1", 30);
for (String r : PUBLIC_ROUTES) builder.addRoute(ip, prefix);   // 全公有 IPv4
builder.addDnsServer("172.19.0.2");                            // 隧道內 fake-IP DNS
builder.setMtu(9000);
builder.setSession("Mesl");
builder.setBlocking(false);
builder.setMetered(false);                                     // 不讓 App 當成計費網路
// 沒有呼叫 allowBypass() → 應用無法繞過 VPN，較嚴格
ParcelFileDescriptor pfd = builder.establish();
Core.INSTANCE.startTun(pfd.detachFd(), protectCallback, ...);
```

- **`PUBLIC_ROUTES`**：74 條 IPv4 網段，精準覆蓋全部公有位址空間，並**刻意排除** `10/8`、`172.16/12`、`192.168/16`、`100.64/10`（CGNAT）、`127/8`、`224/4` 多播、`240/4` 保留段 → 區域網路與內網流量**不進隧道，直連**（對應 UI 的「Bypass LAN and intranet」）。
- **DNS**：`172.19.0.2` 位於 TUN 子網內，由 mihomo 的 fake-IP + `dns-hijack` 接管（`fake-ip` 範圍 `198.18.0.0/15`）。**IPv4 的 DNS 不會洩漏。**
- **核心控制面**：`external-controller` 綁 `127.0.0.1:9688` + 隨機 `secret`，**只監聽本機**，不對外暴露。

也就是說：**裝上、按連線，全機流量（TCP/UDP/ICMP）自動被接管，應用無需任何 proxy 設定 —— 這就是標準的「透明代理」。**

### 4.2 分流能力 ✅

- **全域 / 分應用**：`include` 模式走 `addAllowedApplication()`，`exclude` 模式走 `addDisallowedApplication()`，同時再注入 `PROCESS-NAME` 規則雙保險。
- **規則注入**：可在訂閱規則前後插入自訂規則（`Add front rule` / `Add back rule`），設定存 `SharedPreferences`（`selectedMap` / `appMode` / `apps`），下發時由 `ConfigFiles.withAppRules()` 前置合併。
- **代理鏈**：支援 `hysteria` / `hysteria2` / `tuic` / `trojan` / `vless` / `vmess` / `ss` / `snell` / `anytls` / `mieru` / `wireguard` / `socks5` / `http`。
- **自訂伺服器（Landing node）**：可以填自己的伺服器，並選 **`No relay (direct to landing)`** → 流量直接打到你的機器，不經 Mesl 節點。**這條路讓它理論上能完全脫離 Mesl 的節點。**（代價：仍需登入帳號，且 landing 參數存在雲端帳號內）

### 4.3 三個實質限制 ⚠️

**① IPv6 完全沒有進隧道 —— 會洩漏**

`addAddress` 只有 IPv4，`PUBLIC_ROUTES` 74 條全是 IPv4，DNS 也只有 IPv4 的 `172.19.0.2`。**沒有 `addRoute("::", 0)`，TUN 也沒有 IPv6 位址。**

→ 只要你的行動網路 / Wi-Fi 有 IPv6，**所有 IPv6 流量會走原生路由直連出去**，完全繞過代理。對「透明代理」來說這是硬傷：支援 Happy Eyeballs 的應用會優先用 IPv6，等於直接裸奔。

**緩解**：在 APN / 路由器關掉 IPv6，或系統層封鎖 IPv6。App 本身沒有提供開關。

**② 節點來源鎖在訂閱**

Dart 裡的字串寫得很明白：`No nodes yet. Connect once to fetch the subscription.` —— **節點必須連一次線從伺服器抓**。沒有「匯入 Clash YAML / 貼上訂閱連結 / 手動加節點」的入口（找不到任何 `import` / `paste url` / `subscription url` 的 UI 字串）。

→ 你**不能**把它當成通用 Clash 客戶端餵自己的 `config.yaml`。自訂伺服器只能以 landing node 形式存在。

**③ 只支援 arm64-v8a**

`lib/` 下只有 `arm64-v8a`。老 32 位元機、部分電視盒 / 模擬器裝不上。

### 4.4 額外的「透明代理」場景：給其他裝置用？

Dart 裡確實有 **`allow-lan` / `lan-allowed-ips` / `lan-disallowed-ips`** 這組 mihomo 設定鍵，UI 說明是：

> *"Let phones and other computers on the same network, and virtual machines on this PC, use the proxy through this PC's address. Only private addresses are accepted; enable it on trusted networks only. The system firewall may ask the first time; choose Allow."*

但這段文案是**桌面版**（Windows/macOS）的（APK 裡還帶著 `tray_icon.ico` 等托盤圖示，證明同一套 Dart 程式碼也編譯桌面版）。

- 若在 Android 上啟用 `allow-lan`，mihomo 會在 LAN 上開 mixed-port → 同網段裝置可把它當 **HTTP/SOCKS5 代理**用（**非透明**，客戶端要手動設代理）。
- 要做到「熱點下其他裝置全自動走代理」（真透明），Android 上必須 `iptables -t nat REDIRECT`，**需要 root**。VpnService 的 TUN 只覆蓋本機流量，管不到熱點轉發的封包。

---

## 五、結論與建議

### 判決

**不是監控軟體。** 這是一支用 mihomo（Clash.Meta）當核心、Flutter 做介面的商業訂閱制代理客戶端；權限乾淨、SDK 乾淨、沒有殼、沒有二次載入、更新有簽章釘選。工程品質在「機場客戶端」這個品類裡屬於**偏上**（設定回滾、日誌脫敏、簽章釘選、精細路由表都做對了）。

**可作為透明代理，而且是 App 內建的全域 TUN 透明代理。** 但有兩個必須知道的坑：**IPv6 洩漏**、**節點受訂閱約束**。

### 如果你要拿它當透明代理用，這樣做

```text
1. 登入帳號（節點與設定存在雲端）
2. Proxy chain → Add landing node → 填自己的伺服器
   （hysteria2 / vless / trojan / ss / tuic / wireguard 皆可）
3. Relay 選 "No relay (direct to landing)" → 不經 Mesl 節點
4. Settings → Bypass LAN and intranet 打開（內網直連）
5. 分應用：App mode = exclude，把銀行 / 內網類 App 排除
6. 連線 → 全機 IPv4 流量進 TUN
```

**然後一定要補這一步**（否則 IPv6 裸奔）：

```bash
# 有 root：
sysctl -w net.ipv6.conf.all.disable_ipv6=1
sysctl -w net.ipv6.conf.wlan0.disable_ipv6=1

# 無 root：在 APN 設定把「APN protocol / APN roaming protocol」改成 IPv4
#         家用 Wi-Fi：路由器關閉 IPv6 / RA
```

### 如果你其實想要「自己的節點 + 真透明代理」

這支 App 是繞路。更直接的做法：**裝官方 mihomo / FlClash / ClashMetaForAndroid，直接餵自己的 `config.yaml`**。這支 App 的 `libclash.so` 就是 FlClash 的 mihomo 分支，功能上沒有獨占優勢 —— 你付出的是「節點被鎖在訂閱裡」和「帳號在別人手上」。

### 如果你擔心的是「被監控」

**重點不在這支 App 偷你手機資料（它沒有），而在於你願不願意讓一家公司看到你所有的連線目的地。** 若答案是否，就走上面的 landing node + `No relay` 路線，或改用開源客戶端配自己的伺服器。

---

## 附錄 A：檔案雜湊

```
Mesl.apk                                   717ced5356a09620344129e4081952cb3bc19da603427f321ea4d1ad9009e688
lib/arm64-v8a/libclash.so                  e0ac278488b0ab5add6fc729778c78761c507c7919cfa49d6a3f017c0b2894ed
lib/arm64-v8a/libapp.so                    080f30880b5539460d0c6c4585a205ceec959abe5e57bb1a537a48e13591a0fb
assets/flutter_assets/assets/logo.png      6f4c6d1c248dfceef98860cb30cf9b0150ec807e782c5aabfc5ffcae0f38886d
```

## 附錄 B：APK 內容組成

| 檔案 | 大小 | 說明 |
|---|---|---|
| `classes.dex` / `2` / `3` | 10.3 / 8.0 / 0.65 MB | Kotlin 外殼 + androidx + Flutter 引擎橋接 |
| `lib/arm64-v8a/libclash.so` | 42.6 MB | mihomo 核心（Go，CGO，with_gvisor） |
| `lib/arm64-v8a/libapp.so` | 8.5 MB | Dart AOT 快照（全部業務邏輯） |
| `lib/arm64-v8a/libflutter.so` | 11.3 MB | Flutter 引擎 |
| `lib/arm64-v8a/libcore.so` | 14 KB | JNI 橋（`com.follow.clash.core.Core`） |
| `lib/arm64-v8a/libdartjni.so` | 131 KB | package:jni |
| `assets/geoip.metadb` | 8.6 MB | MaxMind GeoIP 資料庫（規則分流用） |

## 附錄 C：遠端 API 端點（Dart 快照萃取）

```
/api/v1/portal/auth/login              /api/v1/access/getSubscribe
/api/v1/portal/auth/deviceVerify       /api/v1/access/openSubscribe
/api/v1/portal/auth/google             /api/v1/access/clientSettings
/api/v1/portal/auth/twoFactor/verify   /api/v1/access/device/trust
/api/v1/portal/auth/tvLogin            /api/v1/access/passkey/{register,fetch,delete,rename}
/api/v1/portal/passkey/login|options   /api/v1/gateway/comm/config
```

主機：`meslapp.com`、`global.mesl.cloud`、`client.meslapp.com`、`ap-zone.meslapp.com`、`version.meslapp.com`、`dl-zone1.rlose.com`
（含 `api_hosts` 動態換線邏輯 —— 對抗封鎖的常見手法，也意味著端點會變動）

## 附錄 D：自行複驗的指令

```bash
# 1. 驗簽章
keytool -printcert -jarfile Mesl.apk

# 2. 看權限與元件
jadx -d out --show-bad-code Mesl.apk && cat out/resources/AndroidManifest.xml

# 3. 確認核心是 mihomo
strings -n 8 lib/arm64-v8a/libclash.so | grep -i 'MetaCubeX/mihomo'

# 4. 找監控 SDK（應全為 0）
strings classes*.dex | grep -cE 'Lcom/(umeng|igexin|baidu|tencent|alibaba)/'
```
