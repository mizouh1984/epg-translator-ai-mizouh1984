#!/bin/sh
# Rebuild enigma2-plugin-extensions-epgtranslator-ai-mizouh1984_1.0.3_all.ipk locally on Linux / macOS / WSL
# Package name is read directly from CONTROL/control (enigma2-plugin-extensions-epgtranslator-ai-mizouh1984)
# while GitHub repository is mizouh1984/epg-translator-ai-mizouh1984.
set -e
PKG="$(grep '^Package:' CONTROL/control | head -1 | awk '{print $2}')"
VER="$(grep '"version"' version.json | head -1 | sed -E 's/.*"version": *"([^"]+)".*/\1/')"
OUT="${PKG}_${VER}_all.ipk"
WORK="$(mktemp -d)"
mkdir -p "$WORK/control" "$WORK/data"
cp -r CONTROL/* "$WORK/control/"
chmod 755 "$WORK/control/postinst" "$WORK/control/prerm"
sed -i "s/^Version:.*/Version: ${VER}/" "$WORK/control/control"
cp -r usr "$WORK/data/"
echo "2.0" > "$WORK/debian-binary"
(cd "$WORK/control" && tar --owner=0 --group=0 -czf "$WORK/control.tar.gz" .)
(cd "$WORK/data" && tar --owner=0 --group=0 -czf "$WORK/data.tar.gz" .)
(cd "$WORK" && ar r "$OLDPWD/$OUT" debian-binary control.tar.gz data.tar.gz)
rm -rf "$WORK"
echo "Built $OUT successfully!"
