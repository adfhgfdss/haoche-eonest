#!/usr/bin/env bash
# 与安时册 EONEST · 一键出 APK
#
# 依赖：JDK 17+、Android SDK（build-tools 35+、platform android-36）
# 环境变量：
#   ANDROID_SDK      Android SDK 根目录（默认找 $ANDROID_HOME / ~/Android/Sdk）
#   EONEST_KEYS      签名证书 .jks 路径（不给就只出未签名的包）
#   EONEST_KS_PASS   证书口令
#   EONEST_KS_ALIAS  证书别名（默认 eonest）
#
# 用法：./build.sh  →  build/signed.apk
set -e

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"

SDK="${ANDROID_SDK:-${ANDROID_HOME:-$HOME/Android/Sdk}}"
BT="$(ls -d "$SDK"/build-tools/* 2>/dev/null | sort -V | tail -1)"
AJ="$(ls "$SDK"/platforms/android-*/android.jar 2>/dev/null | sort -V | tail -1)"
KEYS="${EONEST_KEYS:-}"
KS_PASS="${EONEST_KS_PASS:-}"
KS_ALIAS="${EONEST_KS_ALIAS:-eonest}"

# 前端只有一个源：仓库根下的 ui/app（打包时同步进 assets）
UI=""
for cand in "$ROOT/ui/app" "$ROOT/eonest/ui/app"; do
  if [ -f "$cand/app.js" ]; then UI="$cand"; break; fi
done

if [ -z "$BT" ] || [ ! -x "$BT/aapt2" ]; then echo "找不到 build-tools，设置 ANDROID_SDK 再试"; exit 1; fi
if [ -z "$AJ" ] || [ ! -f "$AJ" ]; then echo "找不到 android.jar（platform），设置 ANDROID_SDK 再试"; exit 1; fi
[ -n "$UI" ] || { echo "找不到前端 ui/app"; exit 1; }

cd "$HERE"
rm -rf build
mkdir -p build/classes build/dex

echo "== 1/5 同步前端到 assets"
rm -rf assets/ui && mkdir -p assets/ui
cp "$UI/index.html" "$UI/app.css" "$UI/app.js" assets/ui/

echo "== 2/5 编译资源"
"$BT/aapt2" compile --dir res -o build/res.zip
"$BT/aapt2" link -o build/base.apk -I "$AJ" \
    --manifest AndroidManifest.xml -A assets --java build/gen \
    build/res.zip --auto-add-overlay

echo "== 3/5 编译 Java"
javac -source 8 -target 8 -bootclasspath "$AJ" -cp "$AJ" -d build/classes \
    $(find src build/gen -name '*.java')

echo "== 4/5 dex"
"$BT/d8" --min-api 26 --lib "$AJ" --output build/dex \
    $(find build/classes -name '*.class')
cp build/base.apk build/app.apk
(cd build && zip -q -j app.apk dex/classes.dex)

echo "== 5/5 对齐 + 签名"
"$BT/zipalign" -f -p 4 build/app.apk build/aligned.apk
if [ -n "$KEYS" ] && [ -f "$KEYS" ] && [ -n "$KS_PASS" ]; then
    "$BT/apksigner" sign --ks "$KEYS" --ks-pass "pass:$KS_PASS" --key-pass "pass:$KS_PASS" \
        --ks-key-alias "$KS_ALIAS" --out build/signed.apk build/aligned.apk
    echo "签名完成：build/signed.apk"
else
    cp build/aligned.apk build/unsigned.apk
    echo "没有 EONEST_KEYS / EONEST_KS_PASS，只产出未签名包：build/unsigned.apk"
    echo "（未签名包装不上，正式分发请自己生成 keystore）"
fi
ls -lh build/*.apk
