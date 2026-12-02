#!/bin/sh
# 機器人「外骨骼」CLI —— 直接走 App 的 SKILL 廣播通道，不經過大模型
#
#   ./exo.sh probe                        # 全量狀態讀取（105 項傳感器/狀態）
#   ./exo.sh walk forward 120 1000        # 前進 1 秒（速度 20~200）
#   ./exo.sh walk back|left|right 100 800
#   ./exo.sh head left|right|center|nod|shake [angle 0~240]
#   ./exo.sh wing up|down|wave
#   ./exo.sh led 70 | led off
#   ./exo.sh dock                         # 回充電樁（紅外引導，無需地圖）
#   ./exo.sh stop                         # 全停（輪/頭/翅）
#   ./exo.sh log [n]                      # 看機器人日誌
#
# 環境變數：ROBOT=ip:port（默認 192.168.22.197:5555）
set -e
D=${ROBOT:-192.168.22.197:5555}
PKG=com.dsh.ai

skill() {
  adb -s "$D" shell "am broadcast -f 0x20 -a $PKG.SKILL --es json '$1'" >/dev/null
  echo "SKILL $1"
}

case "$1" in
  probe)
    adb -s "$D" shell "am broadcast -f 0x20 -a $PKG.PROBE" >/dev/null
    sleep 5
    adb -s "$D" shell 'awk "BEGIN{RS=\"PROBE-BEGIN\"} END{print \"PROBE-BEGIN\" \$0}" /sdcard/ai.log' | grep "^PROBE get\|managers"
    ;;
  walk)
    DIR=${2:-forward}; SP=${3:-100}; MS=${4:-1000}
    skill "{\"move\":{\"dir\":\"$DIR\",\"speed\":$SP,\"ms\":$MS}}"
    ;;
  head)
    DIR=${2:-center}; A=${3:-120}
    skill "{\"act\":{\"part\":\"head\",\"dir\":\"$DIR\",\"angle\":$A,\"ms\":800}}"
    ;;
  wing)
    skill "{\"act\":{\"part\":\"wing\",\"dir\":\"${2:-wave}\",\"ms\":1200}}"
    ;;
  led)
    B=${2:-70}
    [ "$B" = "off" ] && B=0
    skill "{\"act\":{\"part\":\"led\",\"brightness\":$B}}"
    ;;
  dock)  skill '{"move":{"dir":"dock"}}' ;;
  undock) skill '{"move":{"dir":"undock"}}' ;;
  stop)  skill '{"move":{"dir":"stop"}}' ;;
  log)   adb -s "$D" shell "tail -${2:-20} /sdcard/ai.log" ;;
  *)
    echo "usage: $0 probe | walk <dir> [speed] [ms] | head <dir> [angle] | wing <up|down|wave> | led <0-100|off> | dock | undock | stop | log [n]"
    echo "dir: forward | back | left | right | stop"
    ;;
esac
