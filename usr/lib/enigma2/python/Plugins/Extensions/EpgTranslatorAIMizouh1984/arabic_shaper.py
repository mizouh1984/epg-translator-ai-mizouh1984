# -*- coding: utf-8 -*-
# Pure-Python Arabic Contextual Reshaper & BiDi Line Reorderer for Enigma2
# Works on Python 2.7 and Python 3.x without external pip packages.

import re

try:
    unicode
except NameError:
    unicode = str

ARABIC_MAP = {
    u'\u0621': (u'\uFE80', u'\uFE80', u'\uFE80', u'\uFE80'), # HAMZA
    u'\u0622': (u'\uFE81', u'\uFE81', u'\uFE82', u'\uFE82'), # ALEF MADDA
    u'\u0623': (u'\uFE83', u'\uFE83', u'\uFE84', u'\uFE84'), # ALEF HAMZA ABOVE
    u'\u0624': (u'\uFE85', u'\uFE85', u'\uFE86', u'\uFE86'), # WAW HAMZA
    u'\u0625': (u'\uFE87', u'\uFE87', u'\uFE88', u'\uFE88'), # ALEF HAMZA BELOW
    u'\u0626': (u'\uFE89', u'\uFE8B', u'\uFE8C', u'\uFE8A'), # YEH HAMZA
    u'\u0627': (u'\uFE8D', u'\uFE8D', u'\uFE8E', u'\uFE8E'), # ALEF
    u'\u0628': (u'\uFE8F', u'\uFE91', u'\uFE92', u'\uFE90'), # BEH
    u'\u0629': (u'\uFE93', u'\uFE93', u'\uFE94', u'\uFE94'), # TEH MARBUTA
    u'\u062A': (u'\uFE95', u'\uFE97', u'\uFE98', u'\uFE96'), # TEH
    u'\u062B': (u'\uFE99', u'\uFE9B', u'\uFE9C', u'\uFE9A'), # THEH
    u'\u062C': (u'\uFE9D', u'\uFE9F', u'\uFEA0', u'\uFE9E'), # JEEM
    u'\u062D': (u'\uFEA1', u'\uFEA3', u'\uFEA4', u'\uFEA2'), # HAH
    u'\u062E': (u'\uFEA5', u'\uFEA7', u'\uFEA8', u'\uFEA6'), # KHAH
    u'\u062F': (u'\uFEA9', u'\uFEA9', u'\uFEAA', u'\uFEAA'), # DAL
    u'\u0630': (u'\uFEAB', u'\uFEAB', u'\uFEAC', u'\uFEAC'), # THAL
    u'\u0631': (u'\uFEAD', u'\uFEAD', u'\uFEAE', u'\uFEAE'), # REH
    u'\u0632': (u'\uFEAF', u'\uFEAF', u'\uFEB0', u'\uFEB0'), # ZAIN
    u'\u0633': (u'\uFEB1', u'\uFEB3', u'\uFEB4', u'\uFEB2'), # SEEN
    u'\u0634': (u'\uFEB5', u'\uFEB7', u'\uFEB8', u'\uFEB6'), # SHEEN
    u'\u0635': (u'\uFEB9', u'\uFEBB', u'\uFEBC', u'\uFEBA'), # SAD
    u'\u0636': (u'\uFEBD', u'\uFEBF', u'\uFEC0', u'\uFEBE'), # DAD
    u'\u0637': (u'\uFEC1', u'\uFEC3', u'\uFEC4', u'\uFEC2'), # TAH
    u'\u0638': (u'\uFEC5', u'\uFEC7', u'\uFEC8', u'\uFEC6'), # ZAH
    u'\u0639': (u'\uFEC9', u'\uFECB', u'\uFECC', u'\uFECA'), # AIN
    u'\u063A': (u'\uFECD', u'\uFECF', u'\uFED0', u'\uFECE'), # GHAIN
    u'\u0640': (u'\u0640', u'\u0640', u'\u0640', u'\u0640'), # TATWEEL
    u'\u0641': (u'\uFED1', u'\uFED3', u'\uFED4', u'\uFED2'), # FEH
    u'\u0642': (u'\uFED5', u'\uFED7', u'\uFED8', u'\uFED6'), # QAF
    u'\u0643': (u'\uFED9', u'\uFEDB', u'\uFEDC', u'\uFEDA'), # KAF
    u'\u0644': (u'\uFEDD', u'\uFEDF', u'\uFEE0', u'\uFEDE'), # LAM
    u'\u0645': (u'\uFEE1', u'\uFEE3', u'\uFEE4', u'\uFEE2'), # MEEM
    u'\u0646': (u'\uFEE5', u'\uFEE7', u'\uFEE8', u'\uFEE6'), # NOON
    u'\u0647': (u'\uFEE9', u'\uFEEB', u'\uFEEC', u'\uFEEA'), # HEH
    u'\u0648': (u'\uFEED', u'\uFEED', u'\uFEEE', u'\uFEEE'), # WAW
    u'\u0649': (u'\uFEEF', u'\uFEEF', u'\uFEF0', u'\uFEF0'), # ALEF MAKSURA
    u'\u064A': (u'\uFEF1', u'\uFEF3', u'\uFEF4', u'\uFEF2'), # YEH
    u'\u067E': (u'\uFB56', u'\uFB58', u'\uFB59', u'\uFB57'), # PEH (Persian/Urdu)
    u'\u0686': (u'\uFB7A', u'\uFB7C', u'\uFB7D', u'\uFB7B'), # TCHEH
    u'\u0698': (u'\uFB8A', u'\uFB8A', u'\uFB8B', u'\uFB8B'), # JEH
    u'\u06AF': (u'\uFB92', u'\uFB94', u'\uFB95', u'\uFB93'), # GAF
    u'\u06A9': (u'\uFB8E', u'\uFB90', u'\uFB91', u'\uFB8F'), # KEHEH
    u'\u06CC': (u'\uFBFC', u'\uFBFE', u'\uFBFF', u'\uFBFD'), # FARSI YEH
}

NON_CONNECTING_AFTER = set([
    u'\u0621', u'\u0622', u'\u0623', u'\u0624', u'\u0625',
    u'\u0627', u'\u0629', u'\u062F', u'\u0630', u'\u0631',
    u'\u0632', u'\u0648', u'\u0649', u'\u0698'
])

LAM_ALEF = {
    u'\u0622': (u'\uFEF5', u'\uFEF6'),
    u'\u0623': (u'\uFEF7', u'\uFEF8'),
    u'\u0625': (u'\uFEF9', u'\uFEFA'),
    u'\u0627': (u'\uFEFB', u'\uFEFC'),
}

DIACRITICS = re.compile(u'[\u064B-\u065F\u0670]')
HAS_ARABIC = re.compile(u'[\u0600-\u06FF]')

def _ensure_unicode(text):
    if text is None:
        return u''
    if not isinstance(text, unicode):
        try:
            return text.decode('utf-8')
        except Exception:
            return unicode(text)
    return text

def reshape_arabic_word(word):
    word = DIACRITICS.sub(u'', word)
    chars = list(word)
    result = []
    i = 0
    n = len(chars)
    while i < n:
        ch = chars[i]
        if ch == u'\u0644' and i + 1 < n and chars[i + 1] in LAM_ALEF:
            prev_connects = (i > 0 and chars[i - 1] in ARABIC_MAP and chars[i - 1] not in NON_CONNECTING_AFTER)
            lig = LAM_ALEF[chars[i + 1]][1 if prev_connects else 0]
            result.append(lig)
            i += 2
            continue
        if ch not in ARABIC_MAP:
            result.append(ch)
            i += 1
            continue
        prev_connects = (i > 0 and chars[i - 1] in ARABIC_MAP and chars[i - 1] not in NON_CONNECTING_AFTER)
        next_is_arabic = (i + 1 < n and chars[i + 1] in ARABIC_MAP)
        can_connect_next = next_is_arabic and (ch not in NON_CONNECTING_AFTER)
        forms = ARABIC_MAP[ch]
        if prev_connects and can_connect_next:
            result.append(forms[2]) # medial
        elif prev_connects:
            result.append(forms[3]) # final
        elif can_connect_next:
            result.append(forms[1]) # initial
        else:
            result.append(forms[0]) # isolated
        i += 1
    return u''.join(result)

def shape_rtl_text(text, enabled=True):
    u_text = _ensure_unicode(text)
    if not enabled or not HAS_ARABIC.search(u_text):
        return u_text
    try:
        import arabic_reshaper
        from bidi.algorithm import get_display
        return get_display(arabic_reshaper.reshape(u_text))
    except Exception:
        pass
    lines = u_text.split(u'\n')
    shaped_lines = []
    for line in lines:
        tokens = re.findall(u'[\u0600-\u06FF]+|[^\u0600-\u06FF]+', line)
        out_tokens = []
        for tok in tokens:
            if HAS_ARABIC.search(tok):
                out_tokens.append(reshape_arabic_word(tok)[::-1])
            else:
                out_tokens.append(tok)
        out_tokens.reverse()
        shaped_lines.append(u''.join(out_tokens))
    return u'\n'.join(shaped_lines)
