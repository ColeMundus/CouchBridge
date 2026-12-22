#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
if [[ $EUID == 0 ]]; then echo "Run this installer as your desktop user, without sudo."; exit 1; fi
if [[ ! -f CouchBridge.apk && ! -f build/CouchBridge.apk ]]; then
    echo 'Use the release bundle with the prebuilt TV app, or run ./tv/build.sh first.'; exit 1
fi
if [[ -f SHA256SUMS ]]; then sha256sum --check --quiet SHA256SUMS; fi
if [[ ${1:-} == --deps ]]; then
    sudo apt-get update
    sudo apt-get install -y adb python3 python3-gi gir1.2-gtk-3.0 xdotool x11-utils
    shift
fi
for exe in adb python3 xprop xdotool systemctl systemd-run; do
    if ! command -v "$exe" >/dev/null; then echo "Missing $exe. On Debian/Ubuntu use ./install.sh --deps"; exit 1; fi
done
/usr/bin/python3 -c 'import sys,gi; assert sys.version_info >= (3,10); gi.require_version("Gdk","3.0"); from gi.repository import Gdk,Gio' || {
    echo 'Use Python 3.10+ with PyGObject and GTK 3. On Debian/Ubuntu use ./install.sh --deps'; exit 1; }
dest="$HOME/.local/share/couchbridge/app"
bin="$HOME/.local/bin/couchbridge"
if [[ -e "$bin" ]] && ! grep -qF '# CouchBridge launcher' "$bin"; then
    echo "An unrelated launcher exists at $bin. Move it before installing."; exit 1
fi
install -d "$HOME/.local/bin" "$dest/couchbridge"
install -m644 couchbridge/*.py "$dest/couchbridge/"
if [[ -f CouchBridge.apk ]]; then apk=CouchBridge.apk; else apk=build/CouchBridge.apk; fi
install -m644 "$apk" "$dest/CouchBridge.apk"
cat > "$bin" <<'LAUNCH'
#!/bin/sh
# CouchBridge launcher
cd "$HOME/.local/share/couchbridge/app" || exit 1
exec /usr/bin/python3 -E -s -B -m couchbridge "$@"
LAUNCH
chmod 755 "$bin"
echo "Installed $bin"
if [[ ${1:-} != --no-setup ]]; then exec "$bin" setup; fi
