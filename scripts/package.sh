#!/bin/bash
set -euo pipefail
umask 022
cd "$(dirname "$0")/.."
version=$(python3 -B -c 'from couchbridge import __version__; print(__version__)')
mkdir -p dist
stage=$(mktemp -d)
trap 'rm -rf -- "$stage"' EXIT
chmod 755 "$stage"
app="$stage/usr/lib/couchbridge"
install -d "$stage/DEBIAN" "$stage/usr/bin" "$app/couchbridge"
cat > "$stage/DEBIAN/control" <<EOF
Package: couchbridge
Version: $version
Architecture: all
Maintainer: Cole Mundus <17508437+ColeMundus@users.noreply.github.com>
Section: utils
Priority: optional
Depends: python3 (>= 3.10), python3-xlib, adb
Homepage: https://github.com/ColeMundus/CouchBridge
Description: Map Android TV remote buttons to X11 keyboard shortcuts
 Includes the Android TV companion and interactive pairing tool.
EOF
install -m644 couchbridge/*.py "$app/couchbridge/"
install -m644 keys.conf "$app/"
install -Dm644 build/CouchBridge.apk "$app/build/CouchBridge.apk"
install -Dm644 LICENSE "$stage/usr/share/doc/couchbridge/copyright"
cat > "$stage/usr/bin/couchbridge" <<'EOF'
#!/bin/sh
cd /usr/lib/couchbridge || exit 1
exec /usr/bin/python3 -E -s -B -m couchbridge "$@"
EOF
chmod 755 "$stage/usr/bin/couchbridge"
install -d "$stage/usr/share/applications"
cat > "$stage/usr/share/applications/couchbridge.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=CouchBridge
Comment=Map TV remote buttons to keyboard shortcuts
Exec=/usr/bin/couchbridge
Terminal=true
Icon=input-keyboard
Categories=Utility;
EOF
dpkg-deb --root-owner-group --build "$stage" dist/
