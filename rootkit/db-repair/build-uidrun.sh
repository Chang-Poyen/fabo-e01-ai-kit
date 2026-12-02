#!/bin/sh
# 編譯 uidrun（ARM 靜態可執行，不依賴 libc / NDK）
#   ./build-uidrun.sh
# 產物：./uidrun
set -e
cd "$(dirname "$0")"

BT=${BUILD_TOOLS:-$(ls -d "${ANDROID_HOME:-$HOME/Library/Android/sdk}"/build-tools/* 2>/dev/null | sort -V | tail -1)}
[ -n "$BT" ] && [ -x "$BT/lld" ] || { echo "找不到 build-tools/lld（設 BUILD_TOOLS=...）"; exit 1; }
command -v clang >/dev/null || { echo "找不到 clang（Xcode Command Line Tools）"; exit 1; }

rm -f uidrun.o uidrun
clang -target armv7-linux-androideabi -c uidrun.s -o uidrun.o
"$BT/lld" -flavor gnu -static -e _start -o uidrun uidrun.o
file uidrun
echo "OK $(pwd)/uidrun"
