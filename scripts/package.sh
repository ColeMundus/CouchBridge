#!/bin/bash
# Package only the launcher, source modules, documentation and the signed companion.
set -euo pipefail
cd "$(dirname "$0")/.."
version=$(python3 -B -c 'from couchbridge import __version__; print(__version__)')
name="couchbridge-$version-linux-x11"
mkdir -p dist
stage=$(mktemp -d)
trap 'rm -rf -- "$stage"' EXIT
dest="$stage/$name"
mkdir -p "$dest"/{couchbridge,docs}
install -m 644 couchbridge/*.py "$dest/couchbridge/"
install -m 644 docs/demo.png "$dest/docs/"
install -m 644 README.md LICENSE build/CouchBridge.apk "$dest/"
install -m 755 install.sh "$dest/"
(cd "$dest"; sha256sum install.sh couchbridge/*.py README.md docs/demo.png LICENSE CouchBridge.apk > SHA256SUMS)
tar -C "$stage" --sort=name --owner=0 --group=0 --numeric-owner -czf "dist/$name.tar.gz" "$name"
install -m 644 build/CouchBridge.apk dist/CouchBridge.apk
(cd dist && sha256sum "$name.tar.gz" CouchBridge.apk > SHA256SUMS)
