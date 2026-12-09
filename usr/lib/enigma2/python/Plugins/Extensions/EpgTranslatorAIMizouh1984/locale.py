# -*- coding: utf-8 -*-
# Bilingual & Multilingual UI labels for Epg translator ai mizouh1984

STRINGS = {
    "ar": {
        "title": u"مترجم دليل البرامج الإلكتروني بالذكاء الاصطناعي — mizouh1984",
        "now_playing": u"البرنامج الحالي",
        "next_event": u"البرنامج التالي",
        "original_epg": u"النص الأصلي للدليل",
        "translated_epg": u"الترجمة بالذكاء الاصطناعي",
        "btn_close": u"إغلاق",
        "btn_translate": u"ترجمة الآن",
        "btn_update": u"تحديث أونلاين",
        "btn_setup": u"المفاتيح والإعدادات",
        "translating": u"جاري الترجمة عبر الذكاء الاصطناعي...",
        "no_epg": u"لا توجد بيانات دليل برامج لهذه القناة حالياً.",
        "no_key": u"يرجى إدخال مفتاح الذكاء الاصطناعي (Gemini / Groq) من زر الإعدادات الأزرق.",
        "setup_title": u"إعدادات البلوجن ومفاتيح الذكاء الاصطناعي",
        "provider": u"مزود الذكاء الاصطناعي",
        "model": u"نموذج الذكاء الاصطناعي",
        "api_key": u"مفتاح API للمزود الحالي",
        "target_lang": u"لغة الترجمة المستهدفة",
        "ui_lang": u"لغة واجهة البلوجن",
        "arabic_shape": u"تفعيل تشكيل العربية للريسيفر",
        "auto_update": u"فحص التحديثات تلقائياً عند التشغيل",
        "cache_enabled": u"حفظ الترجمة مؤقتاً لتوفير الرصيد",
        "custom_url": u"رابط الخادم المخصص (Custom URL)",
        "github_repo": u"مستودع التحديثات (GitHub)",
        "saved": u"تم حفظ الإعدادات بنجاح.",
        "checking_update": u"جاري الاتصال بـ GitHub لفحص التحديثات...",
        "up_to_date": u"البلوجن محدث على آخر إصدار متوفر.",
        "update_available": u"يتوفر إصدار جديد! اضغط الأخضر للتثبيت التلقائي.",
        "downloading_ipk": u"جاري تحميل وتثبيت التحديث الجديد...",
        "update_done": u"تم التحديث بنجاح! يرجى إعادة تشغيل الواجهة."
    },
    "en": {
        "title": u"Epg translator ai mizouh1984 — Full HD",
        "now_playing": u"Now Playing",
        "next_event": u"Next Program",
        "original_epg": u"Original EPG Text",
        "translated_epg": u"AI Translated EPG",
        "btn_close": u"Close",
        "btn_translate": u"Translate EPG",
        "btn_update": u"Online Update",
        "btn_setup": u"AI Keys & Setup",
        "translating": u"Translating EPG with AI...",
        "no_epg": u"No EPG event data available for this channel.",
        "no_key": u"Please enter your Gemini / Groq / AI API Key via the Blue Setup button.",
        "setup_title": u"Plugin Settings & AI API Keys",
        "provider": u"AI Provider",
        "model": u"AI Model",
        "api_key": u"Current Provider API Key",
        "target_lang": u"Target Translation Language",
        "ui_lang": u"Plugin Interface Language",
        "arabic_shape": u"Enable Arabic RTL Reshaper",
        "auto_update": u"Auto-Check Updates on Boot",
        "cache_enabled": u"Enable Translation Cache",
        "custom_url": u"Custom AI Endpoint URL",
        "github_repo": u"GitHub OTA Repository",
        "saved": u"Settings saved successfully.",
        "checking_update": u"Checking GitHub for online updates...",
        "up_to_date": u"You already have the latest version installed.",
        "update_available": u"New update available! Press Green to install.",
        "downloading_ipk": u"Downloading and installing IPK update...",
        "update_done": u"Update installed! Restart Enigma2 GUI to apply."
    }
}

def t(ui_lang, key):
    lang = "ar" if ui_lang == "ar" else "en"
    return STRINGS[lang].get(key, STRINGS["en"].get(key, key))
