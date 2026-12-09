#!/bin/sh
# One-line Enigma2 installer for Epg translator ai mizouh1984
set -e
VERSION_JSON_URL="https://raw.githubusercontent.com/mizouh1984/epg-translator-ai-mizouh1984/main/version.json"
FALLBACK_URL="https://github.com/mizouh1984/epg-translator-ai-mizouh1984/releases/latest/download/enigma2-plugin-extensions-epgtranslator-ai-mizouh1984_1.0.1_all.ipk"
URL="$(wget -qO- --no-check-certificate "$VERSION_JSON_URL" 2>/dev/null | grep '"ipk_url"' | head -1 | sed -E 's/.*"ipk_url": *"([^"]+)".*/\1/')"
if [ -z "$URL" ]; then
  URL="$FALLBACK_URL"
fi
TMP="/tmp/enigma2-plugin-extensions-epgtranslator-ai-mizouh1984_1.0.1_all.ipk"
echo "Downloading Epg translator ai mizouh1984 from $URL ..."
wget -q --no-check-certificate -O "$TMP" "$URL" || curl -L -s -o "$TMP" "$URL"
if command -v opkg >/dev/null 2>&1; then
  opkg install --force-reinstall --force-overwrite "$TMP"
else
  dpkg -i --force-overwrite "$TMP"
fi
rm -f "$TMP"
echo "Done! Restart Enigma2 GUI (init 4 && init 3) if needed."
