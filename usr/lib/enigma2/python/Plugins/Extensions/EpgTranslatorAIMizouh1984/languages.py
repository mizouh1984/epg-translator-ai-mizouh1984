# -*- coding: utf-8 -*-
# Official world languages catalog for Epg translator ai mizouh1984

LANGUAGES = [
    ("ar", "Arabic", u"العربية", True),
    ("en", "English", u"English", False),
    ("fr", "French", u"Français", False),
    ("es", "Spanish", u"Español", False),
    ("de", "German", u"Deutsch", False),
    ("it", "Italian", u"Italiano", False),
    ("tr", "Turkish", u"Türkçe", False),
    ("pt", "Portuguese", u"Português", False),
    ("ru", "Russian", u"Русский", False),
    ("fa", "Persian", u"فارسی", True),
    ("ur", "Urdu", u"اردو", True),
    ("ku", "Kurdish (Sorani)", u"کوردی", True),
    ("nl", "Dutch", u"Nederlands", False),
    ("pl", "Polish", u"Polski", False),
    ("el", "Greek", u"Ελληνικά", False),
    ("ro", "Romanian", u"Română", False),
    ("sv", "Swedish", u"Svenska", False),
    ("no", "Norwegian", u"Norsk", False),
    ("da", "Danish", u"Dansk", False),
    ("fi", "Finnish", u"Suomi", False),
    ("cs", "Czech", u"Čeština", False),
    ("sk", "Slovak", u"Slovenčina", False),
    ("hu", "Hungarian", u"Magyar", False),
    ("bg", "Bulgarian", u"Български", False),
    ("uk", "Ukrainian", u"Українська", False),
    ("hr", "Croatian", u"Hrvatski", False),
    ("sr", "Serbian", u"Српски", False),
    ("sq", "Albanian", u"Shqip", False),
    ("zh-CN", "Chinese (Simplified)", u"简体中文", False),
    ("zh-TW", "Chinese (Traditional)", u"繁體中文", False),
    ("ja", "Japanese", u"日本語", False),
    ("ko", "Korean", u"한국어", False),
    ("hi", "Hindi", u"हिन्दी", False),
    ("bn", "Bengali", u"বাংলা", False),
    ("ta", "Tamil", u"தமிழ்", False),
    ("id", "Indonesian", u"Bahasa Indonesia", False),
    ("ms", "Malay", u"Bahasa Melayu", False),
    ("th", "Thai", u"ไทย", False),
    ("vi", "Vietnamese", u"Tiếng Việt", False),
    ("he", "Hebrew", u"עברית", True),
    ("sw", "Swahili", u"Kiswahili", False),
    ("am", "Amharic", u"አማርኛ", False),
    ("az", "Azerbaijani", u"Azərbaycan", False),
    ("ka", "Georgian", u"ქართული", False),
    ("ca", "Catalan", u"Català", False),
    ("tl", "Filipino", u"Filipino", False),
]

RTL_CODES = set([item[0] for item in LANGUAGES if item[3]])

def get_language_name(code):
    for item in LANGUAGES:
        if item[0] == code:
            return "%s (%s)" % (item[2], item[1])
    return code

def is_rtl_language(code):
    return code in RTL_CODES
