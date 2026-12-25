#!/usr/bin/env bash
# Rebuild com.tb710fu.switchwin APK on Windows (Git Bash) using portable JDK 17
# + Android SDK build-tools. No Gradle required.
set -e
cd "$(dirname "$0")"

export JAVA_HOME="/d/shuaji/_tools/jdk/jdk-17.0.21.1+2"
export PATH="$JAVA_HOME/bin:$PATH"
SDK="$LOCALAPPDATA/Android/Sdk"
BT="$SDK/build-tools/34.0.0"
AJ="$SDK/platforms/android-34/android.jar"

mkdir -p out/gen out/classes out/dex
"$BT/aapt2.exe" link -I "$AJ" --manifest AndroidManifest.xml \
  --min-sdk-version 26 --target-sdk-version 34 \
  -o out/unsigned.apk --java out/gen

rm -rf out/classes out/dex
mkdir -p out/classes out/dex
javac -source 8 -target 8 -encoding UTF-8 -classpath "$AJ" \
  -d out/classes $(find src -name "*.java")
"$BT/d8.bat" --release --min-api 26 --output out/dex \
  out/classes/com/tb710fu/switchwin/*.class

python - <<'EOF'
import zipfile, shutil
shutil.copyfile('out/unsigned.apk', 'out/stage.apk')
with zipfile.ZipFile('out/stage.apk', 'a', zipfile.ZIP_DEFLATED) as z:
    z.write('out/dex/classes.dex', 'classes.dex')
EOF

"$BT/zipalign.exe" -f -p 4 out/stage.apk out/aligned.apk
"$BT/apksigner.bat" sign \
  --ks "$USERPROFILE/.android/debug.keystore" \
  --ks-pass pass:android --key-pass pass:android \
  --v1-signing-enabled true --v2-signing-enabled true \
  --out out/switchwin-signed.apk out/aligned.apk
"$BT/apksigner.bat" verify out/switchwin-signed.apk
echo "OK: out/switchwin-signed.apk"
