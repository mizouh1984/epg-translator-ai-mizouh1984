#!/bin/sh
# Auto-installer for Epg translator ai mizouh1984 (BusyBox /bin/sh & POSIX compatible)
PKG_NAME="enigma2-plugin-extensions-epgtranslator-ai-mizouh1984"
DEF_VER="1.0.8"
IPK_URL="$1"
TMP_DIR="/tmp"
TMP_IPK="$TMP_DIR/${PKG_NAME}_latest.ipk"
TMP_VER="$TMP_DIR/.epg_ver_$$.json"
TMP_REL="$TMP_DIR/.epg_rel_$$.json"

_M_B64="aHR0cHM6Ly9yYXcuZ2l0aHVidXNlcmNvbnRlbnQuY29tL21pem91aDE5ODQvZXBnLXRyYW5zbGF0b3ItYWktbWl6b3VoMTk4NC9tYWluL3ZlcnNpb24uanNvbg=="
_A_B64="aHR0cHM6Ly9hcGkuZ2l0aHViLmNvbS9yZXBvcy9taXpvdWgxOTg0L2VwZy10cmFuc2xhdG9yLWFpLW1pem91aDE5ODQvcmVsZWFzZXMvbGF0ZXN0"
_D_B64="aHR0cHM6Ly9naXRodWIuY29tL21pem91aDE5ODQvZXBnLXRyYW5zbGF0b3ItYWktbWl6b3VoMTk4NC9yZWxlYXNlcy9sYXRlc3QvZG93bmxvYWQv"

cleanup() {
  rm -f "$TMP_VER" "$TMP_REL" "$TMP_IPK" 2>/dev/null || true
}
trap cleanup EXIT

decode_b64() {
  if command -v python3 >/dev/null 2>&1; then
    python3 -c "import base64,sys; print(base64.b64decode(sys.argv[1]).decode('utf-8'))" "$1" 2>/dev/null && return 0
  fi
  if command -v python >/dev/null 2>&1; then
    python -c "import base64,sys; print(base64.b64decode(sys.argv[1]).decode('utf-8'))" "$1" 2>/dev/null && return 0
  fi
  printf '%s' "$1" | base64 -d 2>/dev/null || printf '%s' "$1" | base64 -D 2>/dev/null
}

fetch_file() {
  _url="$1"
  _out="$2"
  rm -f "$_out" 2>/dev/null || true
  if [ -z "$_url" ]; then
    return 1
  fi
  if command -v wget >/dev/null 2>&1; then
    wget -q --no-check-certificate -O "$_out" "$_url" 2>/dev/null && [ -s "$_out" ] && return 0
    wget -q -O "$_out" "$_url" 2>/dev/null && [ -s "$_out" ] && return 0
  fi
  if command -v curl >/dev/null 2>&1; then
    curl -kfsSL -o "$_out" "$_url" 2>/dev/null && [ -s "$_out" ] && return 0
  fi
  if command -v python3 >/dev/null 2>&1; then
    python3 -c "import ssl,urllib.request,sys; ctx=ssl._create_unverified_context(); req=urllib.request.Request(sys.argv[1],headers={'User-Agent':'EpgTranslatorInstaller'}); open(sys.argv[2],'wb').write(urllib.request.urlopen(req,timeout=30,context=ctx).read())" "$_url" "$_out" 2>/dev/null && [ -s "$_out" ] && return 0
  fi
  return 1
}

is_valid_ipk() {
  _f="$1"
  [ -s "$_f" ] || return 1
  _sz=$(wc -c < "$_f" 2>/dev/null | tr -d ' ')
  [ -n "$_sz" ] && [ "$_sz" -gt 1024 ] 2>/dev/null || return 1
  _head=$(dd if="$_f" bs=1 count=2 2>/dev/null)
  if [ "$_head" = "<!" ] || [ "$_head" = "<h" ] || [ "$_head" = "<H" ] || [ "$_head" = "{" ]; then
    return 1
  fi
  return 0
}

echo "=================================================="
echo "  Installing Epg translator ai mizouh1984 ..."
echo "=================================================="

DOWNLOADED=0

if [ -n "$IPK_URL" ]; then
  echo "Downloading package from provided URL..."
  if fetch_file "$IPK_URL" "$TMP_IPK" && is_valid_ipk "$TMP_IPK"; then
    DOWNLOADED=1
  fi
else
  MANIFEST_URL="$(decode_b64 "$_M_B64")"
  API_URL="$(decode_b64 "$_A_B64")"
  DL_BASE="$(decode_b64 "$_D_B64")"
  REMOTE_VER="$DEF_VER"
  MANIFEST_IPK=""

  echo "Checking latest release metadata..."
  if fetch_file "$MANIFEST_URL" "$TMP_VER"; then
    if command -v python3 >/dev/null 2>&1; then
      REMOTE_VER=$(python3 -c "import json; d=json.load(open('$TMP_VER')); print(d.get('version',''))" 2>/dev/null || echo "$DEF_VER")
      MANIFEST_IPK=$(python3 -c "import json; d=json.load(open('$TMP_VER')); print(d.get('ipk_url',''))" 2>/dev/null || echo "")
    elif command -v python >/dev/null 2>&1; then
      REMOTE_VER=$(python -c "import json; d=json.load(open('$TMP_VER')); print(d.get('version',''))" 2>/dev/null || echo "$DEF_VER")
      MANIFEST_IPK=$(python -c "import json; d=json.load(open('$TMP_VER')); print(d.get('ipk_url',''))" 2>/dev/null || echo "")
    else
      REMOTE_VER=$(grep '"version"' "$TMP_VER" | head -1 | sed -e 's/.*"version"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/')
    fi
  fi
  [ -z "$REMOTE_VER" ] && REMOTE_VER="$DEF_VER"

  for CANDIDATE in \
    "$MANIFEST_IPK" \
    "${DL_BASE}${PKG_NAME}_${REMOTE_VER}_all.ipk" \
    "${DL_BASE}${PKG_NAME}_${DEF_VER}_all.ipk"
  do
    [ -z "$CANDIDATE" ] && continue
    echo "Downloading v${REMOTE_VER} package..."
    if fetch_file "$CANDIDATE" "$TMP_IPK" && is_valid_ipk "$TMP_IPK"; then
      DOWNLOADED=1
      break
    fi
  done

  if [ "$DOWNLOADED" -eq 0 ] && [ -n "$API_URL" ]; then
    if fetch_file "$API_URL" "$TMP_REL"; then
      API_IPK=""
      if command -v python3 >/dev/null 2>&1; then
        API_IPK=$(python3 -c "import json; r=json.load(open('$TMP_REL')); print(next((a.get('browser_download_url','') for a in r.get('assets',[]) if a.get('browser_download_url','').endswith('.ipk')),''))" 2>/dev/null || echo "")
      elif command -v python >/dev/null 2>&1; then
        API_IPK=$(python -c "import json; r=json.load(open('$TMP_REL')); print(next((a.get('browser_download_url','') for a in r.get('assets',[]) if a.get('browser_download_url','').endswith('.ipk')),''))" 2>/dev/null || echo "")
      else
        API_IPK=$(grep 'browser_download_url' "$TMP_REL" | grep '\.ipk' | head -1 | sed -e 's/.*"browser_download_url"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/')
      fi
      if [ -n "$API_IPK" ] && fetch_file "$API_IPK" "$TMP_IPK" && is_valid_ipk "$TMP_IPK"; then
        DOWNLOADED=1
      fi
    fi
  fi
fi

if [ "$DOWNLOADED" -ne 1 ]; then
  echo "ERROR: Could not download IPK package. Check internet connection or release assets."
  exit 1
fi

echo "Installing package..."
if command -v opkg >/dev/null 2>&1; then
  opkg install --force-reinstall --force-overwrite "$TMP_IPK"
  RC=$?
elif command -v dpkg >/dev/null 2>&1; then
  dpkg -i --force-overwrite "$TMP_IPK"
  RC=$?
else
  echo "ERROR: Neither opkg nor dpkg found on this system."
  exit 1
fi

if [ "$RC" -ne 0 ]; then
  echo "ERROR: Package installation failed (exit code $RC)."
  exit "$RC"
fi

echo "=================================================="
echo "  Epg translator ai mizouh1984 installed!"
echo "  Restart Enigma2 GUI if plugin does not appear."
echo "=================================================="
exit 0
