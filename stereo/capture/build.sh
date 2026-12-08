#!/bin/sh
# 编译双目采集器（ARMv7, API 19, 动态链接）
#   ANDROID_NDK_HOME=/path/to/ndk ./build.sh
set -e
NDK="${ANDROID_NDK_HOME:-/tmp/android-ndk-r25c}"
if [ -d "$NDK/toolchains/llvm/prebuilt/darwin-x86_64" ]; then
  HOST_TAG=darwin-x86_64
else
  HOST_TAG=linux-x86_64
fi
CC="$NDK/toolchains/llvm/prebuilt/$HOST_TAG/bin/armv7a-linux-androideabi19-clang"
[ -x "$CC" ] || { echo "找不到 NDK 编译器: $CC"; echo "设置 ANDROID_NDK_HOME 指向 NDK r25c（含 API 19）"; exit 1; }
$CC -O2 -Wall -o cap_pairs cap_pairs.c
echo "OK -> $(pwd)/cap_pairs"
