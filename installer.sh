#!/bin/sh
# =================================================================
# EPG Translator AI mizouh1984 - Auto Installer & Direct OTA Updater
# Repository: https://github.com/mizouh1984/epg-translator-ai-mizouh1984
# =================================================================

REPO="mizouh1984/epg-translator-ai-mizouh1984"
API_URL="https://api.github.com/repos/$REPO/releases/latest"
TMP_DIR="/tmp"

echo "=================================================="
echo "   EPG Translator AI mizouh1984 - جاري جلب أحدث إصدار..."
echo "=================================================="

if [ -f /usr/bin/dpkg ]; then
    EXT="deb"
else
    EXT="ipk"
fi

RELEASE_DATA=$(wget -qO- "$API_URL" 2>/dev/null || curl -sL "$API_URL" 2>/dev/null)

if [ -z "$RELEASE_DATA" ]; then
    echo "[خطأ] تعذر الاتصال بـ GitHub. تحقق من اتصال الإنترنت."
    exit 1
fi

LATEST_TAG=$(echo "$RELEASE_DATA" | grep -m1 '"tag_name":' | sed -E 's/.*"tag_name": *"([^"]+)".*/\1/')
DOWNLOAD_URL=$(echo "$RELEASE_DATA" | grep -oE "\"browser_download_url\": *\"[^\"]+\.$EXT\"" | head -n1 | sed -E 's/.*"browser_download_url": *"([^"]+)".*/\1/')

if [ -z "$DOWNLOAD_URL" ]; then
    echo "[تنبيه] لم يتم العثور على حزمة بصيغة .$EXT في الإصدار $LATEST_TAG."
    exit 1
fi

FILE_NAME=$(basename "$DOWNLOAD_URL")
TARGET_FILE="$TMP_DIR/$FILE_NAME"

echo "[*] الإصدار المكتشف: $LATEST_TAG"
echo "[*] جاري التحميل المباشر: $FILE_NAME"

wget -q --show-progress -O "$TARGET_FILE" "$DOWNLOAD_URL" 2>/dev/null || curl -L -o "$TARGET_FILE" "$DOWNLOAD_URL"

if [ ! -f "$TARGET_FILE" ]; then
    echo "[خطأ] فشل تحميل ملف التحديث."
    exit 1
fi

echo "[*] جاري التثبيت..."
if [ "$EXT" = "deb" ]; then
    dpkg -i "$TARGET_FILE"
    apt-get update && apt-get install -f -y
else
    opkg install --force-overwrite "$TARGET_FILE"
fi

rm -f "$TARGET_FILE"

echo "=================================================="
echo "   تم تثبيت/تحديث EPG Translator AI ($LATEST_TAG) بنجاح!"
echo "   يرجى إعادة تشغيل واجهة Enigma2 (GUI)."
echo "=================================================="
exit 0
