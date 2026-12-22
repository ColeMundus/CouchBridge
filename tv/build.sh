#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
sdk=${ANDROID_HOME:-$HOME/Android/Sdk}
bt="$sdk/build-tools/35.0.0"
lib="$sdk/platforms/android-35/android.jar"
build=$(realpath -m "${1:-build}")
mkdir -p "$build"/{classes,dex}
"$bt/aapt2" compile --dir tv/res -o "$build/res.zip"
"$bt/aapt2" link -o "$build/unsigned.apk" -I "$lib" --manifest tv/AndroidManifest.xml "$build/res.zip"
javac --release 11 -classpath "$lib" -d "$build/classes" tv/Remote.java
"$bt/d8" --lib "$lib" --min-api 28 --output "$build/dex" "$build"/classes/io/github/couchbridge/tv/*.class
(cd "$build/dex" && zip -q "$build/unsigned.apk" classes.dex)
"$bt/zipalign" -f 4 "$build/unsigned.apk" "$build/aligned.apk"
keys="${COUCHBRIDGE_SIGNING_DIR:-${XDG_DATA_HOME:-$HOME/.local/share}/couchbridge/signing}"
install -d -m 700 "$keys"
umask 077
if ! test -f "$keys/remote.p12"; then
  openssl rand -hex 32 > "$keys/pass"
  keytool -genkeypair -alias remote -keyalg RSA -keysize 3072 -validity 10000 -dname "CN=CouchBridge" -keystore "$keys/remote.p12" -storepass:file "$keys/pass"
fi
"$bt/apksigner" sign --ks "$keys/remote.p12" --ks-pass "file:$keys/pass" --out "$build/CouchBridge.apk" "$build/aligned.apk"
"$bt/apksigner" verify "$build/CouchBridge.apk"
