# Mesl 在 E5 上的透明代理：實測定位

**目標裝置**：`192.168.43.1:5555`｜`ums9158_1h10_cmcc` / model `E5` / brand `RongYue` / Android 13 (SDK 33) / Magisk root
**Mesl**：`cloud.mesl.mesl_lite` v2.0.6，uid `10154`，pid `18267`
**採樣時間**：2026-11-27 15:15–15:25

---

## 一句話結論

**它沒有 iptables / nftables 的透明代理規則。**
「透明代理」= `tun0` 這個 VpnService TUN 介面 + Android 的 **UID 策略路由**；封包由 app 進程內的 mihomo 1.10.0（gVisor stack）直接從 `/dev/tun` 讀走。

```
 各 App (uid ≠ 10154)
        │  普通 socket，完全不知道有代理
        ▼
 ┌──────────────────────────────────────────────┐
 │ ip rule 13000: uidrange 0-10153 / 10155-99999 │  ← 攔截層（核心路由，非 iptables）
 │              → lookup tun0                    │
 └──────────────────────────────────────────────┘
        ▼
   tun0  172.19.0.1/30  MTU 9000  POINTOPOINT
        │  /proc/18267/fd/219 -> /dev/tun
        ▼
 ┌──────────────────────────────────────────────┐
 │ mihomo 1.10.0  in-process  gVisor stack       │  ← 決策層
 │ 3651 rules / 31 groups / 172 anytls nodes     │
 └──────────────────────────────────────────────┘
        │                          │
        │ DIRECT                   │ Proxy (anytls)
        ▼                          ▼
   sipa_eth0 10.37.1.78      60.71.215.31 (JP SoftBank)
   (中國移動 5G NR, 3gnet)
```

---

## 1. 攔截層：UID 策略路由，不是封包重定向

```
13000: from all fwmark 0x0/0x20000 iif lo uidrange 0-10153   lookup tun0
13000: from all fwmark 0x0/0x20000 iif lo uidrange 10155-20153 lookup tun0
13000: from all fwmark 0x0/0x20000 iif lo uidrange 20155-99999 lookup tun0
13000: from all fwmark 0xc0065/0xcffff                          lookup tun0
 12000: from all iif tun0                                       lookup wlan0   ← 回程
 16000/17000: 同款 fwmark / oif 變體                            lookup tun0
```

**關鍵細節**：`uidrange` 刻意跳過 `10154` —— 那是 Mesl 自己的 uid。它自己的 upstream socket 走 `protect(fd)` 加 `SO_MARK` 逃出隧道，所以不會迴圈。

**反證（證明不是 iptables）**：

| 檢查 | 結果 |
|---|---|
| `iptables -t nat -S` | 只有 `tetherctrl_nat_POSTROUTING -o sipa_eth0 MASQUERADE`（熱點 NAT），**無任何代理/重定向規則** |
| `iptables -t mangle -S` | 只有 OEM 的 `routectrl_mangle_INPUT`（按入口打 mark）、`idletimer`、tethering 的 `TCPMSS --clamp-mss-to-pmtu`，**無 TPROXY** |
| `nft list ruleset` | 空 |
| mihomo `/configs` 的 `redir-port` | `0` |
| mihomo `/configs` 的 `tproxy-port` | `0` |
| `port` / `socks-port` | `0` / `0` |

→ **沒有 REDIRECT、沒有 TPROXY、沒有 redir-port。** 純 VpnService。

---

## 2. 決策層：app 進程內的 mihomo

```
PID 18267  cloud.mesl.mesl_lite  (uid 10154)
  fd 219 -> /dev/tun          ← TUN 從這裡進
  fd 149/155 -> *:1053        ← DNS (TCP/UDP)
  fd 196/198 -> 127.0.0.1:7688 ← mixed-port
  fd 153     -> 127.0.0.1:9688 ← external-controller
```

**核心版本**（`GET /version`）：`{"meta":true,"version":"1.10.0"}`

**運行設定**：`/data/data/cloud.mesl.mesl_lite/files/config.yaml`（343,959 bytes）

| 鍵 | 值 |
|---|---|
| `mixed-port` | `7688` |
| `external-controller` | `127.0.0.1:9688` |
| `allow-lan` | `false` |
| `mode` | `rule` |
| `ipv6` | **`false`** |
| `dns.listen` | **`0.0.0.0:1053`** |
| `dns.enhanced-mode` | `fake-ip` |
| `dns.fake-ip-range` | `198.18.0.1/16` |
| `dns.nameserver` | `https://1.1.1.1/dns-query`, `https://8.8.8.8/dns-query` |
| `dns.default-nameserver` | `223.5.5.5`, `119.29.29.29`, `114.114.114.114` |
| `secret` | `ca871495e938b52ae46adcd635ae6c3b` |
| **`tun` 區塊** | **不存在** ← TUN 完全由 VpnService 餵 fd，不走 config |
| `proxies` | 172 個，**全部 `anytls`** |
| `proxy-groups` | 31 個 |
| `rules` | 3651 條 |
| `rule-providers` | `cn-domain.mrs`（532 KB，jsDelivr/MetaCubeX） |

檔案佈局：

```
files/
├── config.yaml         343,959  運行中
├── config.base.yaml    365,591  未套用 app 分流的基底
├── config.good.yaml    365,591  回滾用（核心拒絕新設定時退回）
├── runtime.yaml        365,591
├── controller.key           32  ← 就是上面的 secret，明文
├── settings.json         1,012
├── profile.yaml        390,028
├── geoip.metadb      8,632,071
└── ruleset/cn-domain.mrs  532,882
```

---

## 3. 出口層

| 路徑 | 出口 |
|---|---|
| `DIRECT` | `sipa_eth0` `10.37.1.78`（中國移動 5G NR，APN `3gnet`） |
| Proxy | anytls 節點；當前選中 `🇯🇵 日本 12 家宽 Softbank` |

**實測**（經 `127.0.0.1:7688` forwarded）：

```
curl -x http://127.0.0.1:17688 https://api.ipify.org
→ 60.71.215.31
→ {"country":"Japan","regionName":"Tokyo","isp":"SoftBank Corp."}
```

---

## 4. 本機的三個入口

| 位址 | 用途 | LAN 可達？ |
|---|---|---|
| `127.0.0.1:7688` | mixed HTTP/SOCKS5 | ❌ 綁 loopback |
| `0.0.0.0:1053` | fake-IP DNS | ✅ **對 LAN 開放** |
| `127.0.0.1:9688` | external-controller | ❌ |

`1053` 這個是**意外暴露**：`allow-lan: false`，但 `dns.listen` 寫死 `0.0.0.0:1053`，所以熱點上任何裝置都能拿它當 DNS。

```
dig @192.168.43.1 -p 1053 example.com   → 198.18.0.9    ← fake-IP，會借道隧道
dig @192.168.43.1        example.com    → 172.66.147.243 ← dnsmasq，真 IP，直連
```

---

## 5. 流量確實在隧道裡（live API 證據）

```
GET /connections
 172.19.0.1 -> api.map.baidu.com:443    proc com.android.messaging  chain [DIRECT]
 172.19.0.1 -> 112.80.180.72:8080       proc com.tencent.mm         chain [DIRECT]
 172.19.0.1 -> sipplm03.rcs01.5gm.wo.cn proc com.android.messaging  chain [DIRECT]
```

`sourceIP` 全是 `172.19.0.1` = tun0 位址。所有 App 的連線都被換成 tun0 的源位址交給 mihomo 分流 —— 這就是「透明」的具體表現。

---

## 6. 能不能給熱點上其他裝置用？

**現況：不行。** `allow-lan: false` → 7688 只綁 loopback；熱點 `192.168.43.0/24` 的轉發流量沒有任何重定向規則，走 `sipa_eth0` 直出。

**實測：可以熱開，但只是 HTTP 代理（非透明）**

```bash
SEC=$(adb -s 192.168.43.1:5555 exec-out 'su -c "cat /data/data/cloud.mesl.mesl_lite/files/controller.key"')
adb forward tcp:19688 tcp:9688

# 開
curl -X PATCH -H "Authorization: Bearer $SEC" \
     -d '{"allow-lan":true}' http://127.0.0.1:19688/configs
# → 7688 立刻綁 0.0.0.0，其他裝置可用 http://192.168.43.1:7688

# 關（重連也會自己恢復成 false）
curl -X PATCH -H "Authorization: Bearer $SEC" \
     -d '{"allow-lan":false}' http://127.0.0.1:19688/configs
```

實測其他裝置 `curl -x http://192.168.43.1:7688 https://api.ipify.org` → `60.71.215.31`（同一顆日本節點）。

**要「真透明」（熱點裝置無感）**，這台有 Magisk，可以：

```bash
# 先讓 mihomo 開一個 redir 入口（API 熱改，或改 config）
# 再把熱點轉發流量重定向進去
iptables -t nat -A PREROUTING -i wlan0 -p tcp -j REDIRECT --to-ports 7688
# UDP 需要 tproxy，另需 ip rule fwmark 配合，較麻煩
```

> 注意：`iptables` 這條規則會影響熱點上所有裝置，包含你自己的 Mac。做完記得刪。

---

## 7. 順手拿到的營運資訊

`settings.json`：

```json
{"locale":"zh","allowLan":false,"mixedPort":7688,"lanBypass":true,
 "apiHosts":["api-m.dirvt.com","ap-zone.meslapp.com"],
 "apiZone":"cn","apiHostsSrc":"zone","apiRefresh":21600,
 "loginOptions":{"rp":"meslcloud.com","pkUrl":"https://panel.meslcloud.org/#/app-passkey"},
 "sync":{"on":false,"chains":false,"acct":"06053b6d"},
 "node":"🇯🇵 日本 12 家宽 Softbank"}
```

- 真實 API 入口是 `api-m.dirvt.com`（靜態分析時只看到 `meslapp.com`），另有 zone 換線機制（`apiZone: cn`）
- 管理面板在 `panel.meslcloud.org`
- 帳號 sync id：`06053b6d`
- Google OAuth client：`558216404034-redrn8njc2la5pijji8fklbp0513k78h.apps.googleusercontent.com`

## 8. 安全面提醒

1. **controller secret 明文落盤**：`files/controller.key`，同值也寫在 `config.yaml`。任何拿到 root 或 adb 的程式都能完全控制這個代理（改節點、改規則、看所有連線）。
2. **`0.0.0.0:1053` 對 LAN 開放**，與 `allow-lan: false` 自相矛盾。連上熱點的人可白嫖它的 DNS 與隧道。
3. **`ipv6: false`** + TUN 只有 IPv4 → IPv6 流量完全繞過（靜態分析已預測，實測一致）。
4. `settings.json` 裡 `sync.on: false` → 自訂規則/節點目前沒有同步到雲端。

---

## 附：完整複現指令

```bash
D=192.168.43.1:5555
SEC=$(adb -s $D exec-out 'su -c "cat /data/data/cloud.mesl.mesl_lite/files/controller.key"')

# 攔截層
adb -s $D shell 'ip rule show | grep tun0'
adb -s $D shell 'ip -d link show tun0'
adb -s $D shell 'su -c "ls -l /proc/18267/fd | grep tun"'

# 決策層
adb -s $D shell 'su -c "cat /data/data/cloud.mesl.mesl_lite/files/config.yaml"' > config.yaml
adb forward tcp:19688 tcp:9688
curl -H "Authorization: Bearer $SEC" http://127.0.0.1:19688/configs
curl -H "Authorization: Bearer $SEC" http://127.0.0.1:19688/connections

# 出口
adb forward tcp:17688 tcp:7688
curl -x http://127.0.0.1:17688 https://api.ipify.org

# 確認不是 iptables
adb -s $D shell 'su -c "iptables -t nat -S; iptables -t mangle -S"' | grep -iE 'redirect|tproxy|mark'
```
