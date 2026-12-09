#!/bin/sh
# One-line Enigma2 installer for Epg translator ai mizouh1984
set -e
URL="https://github.com/mizouh1984/epg-translator-ai-mizouh1984/releases/latest/download/enigma2-plugin-extensions-epgtranslator-ai-mizouh1984_1.0.0_all.ipk"
TMP="/tmp/enigma2-plugin-extensions-epgtranslator-ai-mizouh1984_1.0.0_all.ipk"
echo "Downloading Epg translator ai mizouh1984 v1.0.0..."
wget -q --no-check-certificate -O "$TMP" "$URL" || curl -L -s -o "$TMP" "$URL"
if command -v opkg >/dev/null 2>&1; then
  opkg install --force-overwrite "$TMP"
else
  dpkg -i --force-overwrite "$TMP"
fi
rm -f "$TMP"
echo "Done! Restart Enigma2 GUI (init 4 && init 3) if needed."
