#!/bin/sh
# Installer script for Epg translator ai mizouh1984
set -e
IPK_URL="$1"
if [ -z "$IPK_URL" ]; then
  echo "Usage: sh installer.sh <DIRECT_IPK_URL>"
  exit 1
fi
TMP="/tmp/enigma2-plugin-extensions-epgtranslator-ai-mizouh1984_1.0.4_all.ipk"
echo "Downloading Epg translator ai mizouh1984 ..."
wget -q --no-check-certificate -O "$TMP" "$IPK_URL" || curl -L -s -o "$TMP" "$IPK_URL"
if command -v opkg >/dev/null 2>&1; then
  opkg install --force-reinstall --force-overwrite "$TMP"
else
  dpkg -i --force-overwrite "$TMP"
fi
rm -f "$TMP"
echo "Done! Restart Enigma2 GUI (init 4 && init 3) if needed."
