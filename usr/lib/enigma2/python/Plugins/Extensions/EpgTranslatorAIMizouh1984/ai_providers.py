# -*- coding: utf-8 -*-
# Dual-mode Batch EPG Translation Engine + SQLite MD5 Cache (epg_cache.db)
# 1) Smart SQLite caching (epg_cache.db) with MD5 keys for instant 0ms hits (>80% API reduction)
# 2) Single-request JSON array Batch Translation for 5-10 upcoming EPG events
# 3) Dual-mode: Free Auto Mode (No API Key) + Multi-Provider AI (Gemini, Groq, OpenAI, DeepSeek, OpenRouter)
# Python 2.7 and Python 3.x compatible using standard library only.

import hashlib
import json
import os
import re
import socket
import ssl
import threading
import time

try:
    import sqlite3
except Exception:
    sqlite3 = None

try:
    import urllib.request as urllib_request
    import urllib.error as urllib_error
    import urllib.parse as urllib_parse
except ImportError:
    import urllib2 as urllib_request
    import urllib2 as urllib_error
    import urllib as urllib_parse

try:
    import http.cookiejar as _cookiejar_mod
except ImportError:
    import cookielib as _cookiejar_mod

from .config_manager import CACHE_DB_FILE
from .languages import get_language_name

PROVIDERS = {
    "free": {
        "label": "Free Auto (No Key Needed)",
        "default_model": "auto-free",
    },
    "gemini": {
        "label": "Google Gemini",
        "default_model": "gemini-2.5-flash",
    },
    "groq": {
        "label": "Groq Cloud",
        "endpoint": "https://api.groq.com/openai/v1/chat/completions",
        "default_model": "llama-3.3-70b-versatile",
    },
    "openai": {
        "label": "OpenAI",
        "endpoint": "https://api.openai.com/v1/chat/completions",
        "default_model": "gpt-4o-mini",
    },
    "deepseek": {
        "label": "DeepSeek",
        "endpoint": "https://api.deepseek.com/chat/completions",
        "default_model": "deepseek-chat",
    },
    "openrouter": {
        "label": "OpenRouter",
        "endpoint": "https://openrouter.ai/api/v1/chat/completions",
        "default_model": "google/gemini-2.0-flash-exp:free",
    },
    "custom": {
        "label": "Custom AI Endpoint",
        "endpoint": "",
        "default_model": "custom-model",
    },
}

_DB_LOCK = threading.Lock()
_DB_READY = False
_MEM_CACHE = {}
_POLL_COOLDOWN_UNTIL = 0.0
_CB_LOCK = threading.Lock()
_HOST_COOLDOWN = {}
_BING_LOCK = threading.Lock()
_BING_SESSION = {"opener": None, "ig": "", "token": "", "key": "", "ts": 0.0}
_ORIG_GAI = socket.getaddrinfo
_DNS_PATCHED = False

def _install_ipv4_first_dns():
    global _DNS_PATCHED
    if _DNS_PATCHED:
        return
    _DNS_PATCHED = True
    def _v4_first(host, port, family=0, type=0, proto=0, flags=0):
        res = _ORIG_GAI(host, port, family, type, proto, flags)
        if family == 0 and res:
            try:
                res = sorted(res, key=lambda item: 0 if item[0] == socket.AF_INET else 1)
            except Exception:
                pass
        return res
    try:
        socket.getaddrinfo = _v4_first
    except Exception:
        pass

_install_ipv4_first_dns()

def _host_is_cooling(host):
    now_t = time.time()
    with _CB_LOCK:
        until = _HOST_COOLDOWN.get(host, 0.0)
        return now_t < until

def _mark_host_cooldown(host, secs=90.0):
    with _CB_LOCK:
        _HOST_COOLDOWN[host] = time.time() + float(secs)

def _clear_host_cooldowns():
    with _CB_LOCK:
        _HOST_COOLDOWN.clear()

def _to_text(val):
    if val is None:
        return u""
    if isinstance(val, bytes):
        try:
            return val.decode("utf-8", errors="ignore")
        except Exception:
            return str(val)
    return val

def _to_utf8_bytes(val):
    txt = _to_text(val)
    try:
        return txt.encode("utf-8", errors="ignore")
    except Exception:
        return str(txt).encode("utf-8", errors="ignore")

def _md5_hex(text):
    return hashlib.md5(_to_utf8_bytes(text)).hexdigest()

def _event_md5(title, short_desc, ext_desc):
    raw = u"%s|%s|%s" % (_to_text(title).strip(), _to_text(short_desc).strip(), _to_text(ext_desc).strip())
    return _md5_hex(raw)

def _cache_key(mode_tag, target_lang, text_md5):
    return _md5_hex(u"%s|%s|%s" % (mode_tag, target_lang, text_md5))

def _init_db_locked():
    global _DB_READY
    if _DB_READY or sqlite3 is None:
        return
    folder = os.path.dirname(CACHE_DB_FILE)
    if folder and not os.path.exists(folder):
        try:
            os.makedirs(folder)
        except Exception:
            pass
    conn = sqlite3.connect(CACHE_DB_FILE, timeout=10.0)
    try:
        try:
            conn.execute("PRAGMA journal_mode=WAL")
        except Exception:
            pass
        conn.execute(
            """CREATE TABLE IF NOT EXISTS epg_translations (
                cache_key TEXT PRIMARY KEY,
                text_md5 TEXT NOT NULL,
                target_lang TEXT NOT NULL,
                mode_tag TEXT NOT NULL,
                title_tr TEXT NOT NULL,
                short_tr TEXT NOT NULL,
                ext_tr TEXT NOT NULL,
                engine TEXT NOT NULL,
                hits INTEGER NOT NULL DEFAULT 1,
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL
            )"""
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_epg_text_md5 ON epg_translations(text_md5, target_lang)")
        conn.commit()
        _DB_READY = True
    finally:
        conn.close()

def _resolve_mode(cfg):
    provider = cfg.get("provider", "gemini")
    api_key = cfg.get("api_keys", {}).get(provider, "").strip()
    use_free = (provider == "free") or (not api_key and bool(cfg.get("fallback_free_no_key", True)))
    mode_tag = "free" if use_free else provider
    return provider, api_key, use_free, mode_tag

def _is_untranslated_identical(title_orig, short_orig, ext_orig, r_title, r_short, r_ext, target_lang):
    orig_join = u"%s %s %s" % (_to_text(title_orig), _to_text(short_orig), _to_text(ext_orig))
    res_join = u"%s %s %s" % (_to_text(r_title), _to_text(r_short), _to_text(r_ext))
    orig_s = orig_join.strip()
    res_s = res_join.strip()
    if not orig_s:
        return False
    if not res_s:
        return True
    if target_lang in ("ar", "fa", "ur", "ku"):
        orig_non_ar = sum(1 for ch in orig_s if ch.isalpha() and not (u"\u0600" <= ch <= u"\u06FF"))
        res_ar = sum(1 for ch in res_s if u"\u0600" <= ch <= u"\u06FF")
        if orig_non_ar >= 5 and res_ar < 2:
            return True
    if res_s == orig_s:
        if target_lang in ("ar", "fa", "ur", "ku", "ru", "uk", "bg", "el", "he", "hi", "ja", "ko", "zh-CN", "zh-TW"):
            return True
        non_ascii_letters = sum(1 for ch in orig_s if ch.isalpha())
        if non_ascii_letters >= 12:
            return True
    return False

def get_cached_translation(cfg, title, short_desc, ext_desc):
    if not cfg.get("cache_enabled", True):
        return None
    title_t = _to_text(title).strip()
    short_t = _to_text(short_desc).strip()
    ext_t = _to_text(ext_desc).strip()
    if not title_t and not short_t and not ext_t:
        return None

    target_lang = cfg.get("target_lang", "ar")
    _provider, _api_key, _use_free, mode_tag = _resolve_mode(cfg)
    text_md5 = _event_md5(title_t, short_t, ext_t)
    key_id = _cache_key(mode_tag, target_lang, text_md5)

    if sqlite3 is None:
        hit = _MEM_CACHE.get(key_id)
        if hit and _is_untranslated_identical(title_t, short_t, ext_t, hit.get("title", ""), hit.get("short_desc", ""), hit.get("ext_desc", ""), target_lang):
            return None
        return hit

    with _DB_LOCK:
        try:
            _init_db_locked()
            conn = sqlite3.connect(CACHE_DB_FILE, timeout=10.0)
            try:
                cur = conn.execute(
                    "SELECT title_tr, short_tr, ext_tr, engine FROM epg_translations WHERE cache_key = ? LIMIT 1",
                    (key_id,)
                )
                row = cur.fetchone()
                if row is None:
                    cur = conn.execute(
                        "SELECT cache_key, title_tr, short_tr, ext_tr, engine FROM epg_translations WHERE text_md5 = ? AND target_lang = ? ORDER BY updated_at DESC LIMIT 1",
                        (text_md5, target_lang)
                    )
                    row2 = cur.fetchone()
                    if row2 is None:
                        return None
                    hit_key, r_title, r_short, r_ext, r_engine = row2
                else:
                    hit_key = key_id
                    r_title, r_short, r_ext, r_engine = row
                eng_s = str(r_engine or "").strip()
                if eng_s in ("TMDB", "EPG", "EPG (Offline)") or _is_untranslated_identical(title_t, short_t, ext_t, r_title, r_short, r_ext, target_lang):
                    try:
                        conn.execute("DELETE FROM epg_translations WHERE cache_key = ?", (hit_key,))
                        conn.commit()
                    except Exception:
                        pass
                    return None
                now_ts = int(time.time())
                conn.execute(
                    "UPDATE epg_translations SET hits = hits + 1, updated_at = ? WHERE cache_key = ?",
                    (now_ts, hit_key)
                )
                conn.commit()
                return {
                    "title": r_title,
                    "short_desc": r_short,
                    "ext_desc": r_ext,
                    "engine": r_engine,
                    "cached": True,
                }
            finally:
                conn.close()
        except Exception:
            return _MEM_CACHE.get(key_id)

def _save_cached_batch(mode_tag, target_lang, records):
    if not records:
        return
    valid_records = []
    for rec in records:
        res = rec.get("result") or {}
        if not (res.get("title") or res.get("short_desc") or res.get("ext_desc")):
            continue
        eng_s = str(res.get("engine") or "").strip()
        if eng_s in ("TMDB", "EPG", "EPG (Offline)"):
            continue
        orig_ev = rec.get("orig") or {}
        if orig_ev and _is_untranslated_identical(
            orig_ev.get("title", ""), orig_ev.get("short", ""), orig_ev.get("ext", ""),
            res.get("title", ""), res.get("short_desc", ""), res.get("ext_desc", ""),
            target_lang
        ):
            continue
        valid_records.append(rec)
    if not valid_records:
        return

    if sqlite3 is None:
        for rec in valid_records:
            key_id = _cache_key(mode_tag, target_lang, rec["text_md5"])
            _MEM_CACHE[key_id] = rec["result"]
        return

    now_ts = int(time.time())
    rows = []
    for rec in valid_records:
        res = rec["result"]
        key_id = _cache_key(mode_tag, target_lang, rec["text_md5"])
        rows.append((
            key_id,
            rec["text_md5"],
            target_lang,
            mode_tag,
            _to_text(res.get("title", "")),
            _to_text(res.get("short_desc", "")),
            _to_text(res.get("ext_desc", "")),
            _to_text(res.get("engine", mode_tag)),
            1,
            now_ts,
            now_ts,
        ))
    if not rows:
        return

    with _DB_LOCK:
        try:
            _init_db_locked()
            conn = sqlite3.connect(CACHE_DB_FILE, timeout=10.0)
            try:
                conn.executemany(
                    """INSERT OR REPLACE INTO epg_translations
                    (cache_key, text_md5, target_lang, mode_tag, title_tr, short_tr, ext_tr, engine, hits, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    rows
                )
                cur = conn.execute("SELECT COUNT(*) FROM epg_translations")
                total = cur.fetchone()[0]
                if total > 5000:
                    conn.execute(
                        "DELETE FROM epg_translations WHERE cache_key IN (SELECT cache_key FROM epg_translations ORDER BY updated_at ASC LIMIT ?)",
                        (total - 4000,)
                    )
                conn.commit()
            finally:
                conn.close()
        except Exception:
            pass

def get_cache_stats():
    if sqlite3 is None or not os.path.exists(CACHE_DB_FILE):
        return (len(_MEM_CACHE), 0)
    with _DB_LOCK:
        try:
            _init_db_locked()
            conn = sqlite3.connect(CACHE_DB_FILE, timeout=5.0)
            try:
                row = conn.execute("SELECT COUNT(*), COALESCE(SUM(hits), 0) FROM epg_translations").fetchone()
                return (int(row[0] or 0), int(row[1] or 0))
            finally:
                conn.close()
        except Exception:
            return (0, 0)

def _ssl_context():
    try:
        return ssl.create_default_context()
    except Exception:
        return None

def _http_get_json(url, timeout=15):
    req = urllib_request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) EpgTranslatorAIMizouh1984/1.1.7"
    })
    ctx = _ssl_context()
    resp = urllib_request.urlopen(req, timeout=timeout, context=ctx) if ctx is not None else urllib_request.urlopen(req, timeout=timeout)
    return json.loads(resp.read().decode("utf-8"))

def _http_post_json(url, payload, headers=None, timeout=25):
    body = json.dumps(payload).encode("utf-8")
    req_headers = {
        "Content-Type": "application/json",
        "User-Agent": "EpgTranslatorAIMizouh1984/1.1.7"
    }
    if headers:
        req_headers.update(headers)
    req = urllib_request.Request(url, data=body, headers=req_headers)
    ctx = _ssl_context()
    try:
        resp = urllib_request.urlopen(req, timeout=timeout, context=ctx) if ctx is not None else urllib_request.urlopen(req, timeout=timeout)
        return json.loads(resp.read().decode("utf-8"))
    except urllib_error.HTTPError as e:
        err_body = ""
        try:
            err_body = e.read().decode("utf-8")
        except Exception:
            pass
        raise RuntimeError("HTTP %s: %s" % (e.code, err_body[:240]))

def _extract_json_value(text):
    cleaned = (text or "").strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if len(lines) >= 3:
            cleaned = "\n".join(lines[1:-1]).strip()
    arr_start = cleaned.find("[")
    obj_start = cleaned.find("{")
    if arr_start != -1 and (obj_start == -1 or arr_start < obj_start):
        arr_end = cleaned.rfind("]")
        if arr_end > arr_start:
            return json.loads(cleaned[arr_start:arr_end + 1])
    if obj_start != -1:
        obj_end = cleaned.rfind("}")
        if obj_end > obj_start:
            return json.loads(cleaned[obj_start:obj_end + 1])
    return json.loads(cleaned)

def _chunk_text_for_mymemory(txt, max_chars=430):
    t = _to_text(txt).strip()
    if len(t) <= max_chars:
        return [t] if t else []
    chunks = []
    cur = u""
    parts = re.split(r"(?<=[.!?\n])\s+", t)
    for part in parts:
        p = part.strip()
        if not p:
            continue
        if len(p) > max_chars:
            if cur:
                chunks.append(cur)
                cur = u""
            words = p.split()
            buf = u""
            for w in words:
                cand = (buf + u" " + w).strip() if buf else w
                if len(cand) > max_chars and buf:
                    chunks.append(buf)
                    buf = w
                else:
                    buf = cand
            if buf:
                chunks.append(buf)
            continue
        cand = (cur + u" " + p).strip() if cur else p
        if len(cand) <= max_chars:
            cur = cand
        else:
            if cur:
                chunks.append(cur)
            cur = p
    if cur:
        chunks.append(cur)
    return chunks or [t[:max_chars]]


_FREE_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36"

def _is_valid_free_output(src_txt, out_txt, target_lang):
    out_s = _to_text(out_txt).strip()
    src_s = _to_text(src_txt).strip()
    if not out_s:
        return False
    low = out_s.lower()
    if "mymemory warning" in low or "query length limit" in low or "invalid language" in low or "please select two distinct" in low:
        return False
    if target_lang in ("ar", "fa", "ur", "ku"):
        non_ar = sum(1 for ch in src_s if ch.isalpha() and not (u"\u0600" <= ch <= u"\u06FF"))
        ar_out = sum(1 for ch in out_s if u"\u0600" <= ch <= u"\u06FF")
        if non_ar >= 5 and ar_out < 1:
            return False
    return True


def _extract_clients5_text(data):
    if isinstance(data, list) and data:
        if all(isinstance(x, (str,)) or (hasattr(x, "strip") and not isinstance(x, bytes)) for x in data):
            cleaned = [_to_text(x).strip() for x in data if _to_text(x).strip()]
            if len(cleaned) == 2 and len(cleaned[1]) <= 5 and cleaned[1].isalpha():
                return cleaned[0]
            return u" ".join(cleaned).strip()
        parts = []
        for item in data:
            if isinstance(item, list) and item and item[0]:
                parts.append(_to_text(item[0]))
            elif isinstance(item, dict) and item.get("trans"):
                parts.append(_to_text(item.get("trans")))
            elif isinstance(item, (str,)) or (hasattr(item, "strip") and not isinstance(item, bytes)):
                s = _to_text(item).strip()
                if s and len(data) == 1:
                    parts.append(s)
        return u"".join(parts).strip()
    if isinstance(data, dict):
        if data.get("sentences"):
            return u"".join([_to_text(s.get("trans", "")) for s in data.get("sentences", []) if isinstance(s, dict)]).strip()
    return u""


def _extract_multiq_list(data, expected_n):
    if not isinstance(data, list) or not data:
        return None
    if expected_n == 1:
        single = _extract_clients5_text(data)
        return [single] if single else None
    if len(data) != expected_n:
        return None
    out = []
    for item in data:
        if isinstance(item, list) and item:
            out.append(_to_text(item[0]).strip())
        elif isinstance(item, dict) and item.get("trans"):
            out.append(_to_text(item.get("trans")).strip())
        elif isinstance(item, (str,)) or (hasattr(item, "strip") and not isinstance(item, bytes)):
            out.append(_to_text(item).strip())
        else:
            out.append(u"")
    return out


def _bing_lang(code, sample_txt=""):
    c = (code or "").strip().lower()
    if not c or c == "auto":
        return "auto-detect"
    base = c.split("-")[0]
    if base == "sr":
        has_cyr = any(u"\u0400" <= ch <= u"\u04FF" for ch in _to_text(sample_txt))
        return "sr-Cyrl" if has_cyr else "sr-Latn"
    if c == "zh-cn":
        return "zh-Hans"
    if c == "zh-tw":
        return "zh-Hant"
    if base == "tl":
        return "fil"
    if base == "no":
        return "nb"
    return base


def _get_bing_session(force_refresh=False):
    with _BING_LOCK:
        now_t = time.time()
        if (not force_refresh) and _BING_SESSION["token"] and (now_t - _BING_SESSION["ts"] < 600.0):
            return _BING_SESSION["opener"], _BING_SESSION["ig"], _BING_SESSION["token"], _BING_SESSION["key"]
        ctx = _ssl_context()
        handlers = [_urllib_cookie_handler()]
        if ctx is not None:
            try:
                handlers.append(urllib_request.HTTPSHandler(context=ctx))
            except Exception:
                pass
        opener = urllib_request.build_opener(*handlers)
        req = urllib_request.Request("https://www.bing.com/translator", headers={
            "User-Agent": _FREE_UA,
            "Accept-Language": "en-US,en;q=0.9",
        })
        html = opener.open(req, timeout=4.5).read().decode("utf-8", "ignore")
        ig_m = re.search(r'IG:"([A-Z0-9]+)"', html)
        tk_m = re.search(r'params_AbusePreventionHelper\s*=\s*\[(\d+),\"([^\"]+)\"', html)
        if not ig_m or not tk_m:
            raise RuntimeError("Bing token unavailable")
        _BING_SESSION["opener"] = opener
        _BING_SESSION["ig"] = ig_m.group(1)
        _BING_SESSION["key"] = tk_m.group(1)
        _BING_SESSION["token"] = tk_m.group(2)
        _BING_SESSION["ts"] = now_t
        return opener, _BING_SESSION["ig"], _BING_SESSION["token"], _BING_SESSION["key"]


def _urllib_cookie_handler():
    return urllib_request.HTTPCookieProcessor(_cookiejar_mod.CookieJar())


def _call_bing_chunk(texts, fl_code, tl_code, target_lang):
    joined = u"\n".join([u"[[%d]] %s" % (i, _to_text(t).replace("[[", "[").replace("]]", "]")) for i, t in enumerate(texts)])
    for attempt in range(2):
        opener, ig, token, key = _get_bing_session(force_refresh=(attempt == 1))
        body = urllib_parse.urlencode({
            "fromLang": fl_code,
            "text": _to_utf8_bytes(joined),
            "to": tl_code,
            "token": token,
            "key": key,
        }).encode("utf-8")
        req = urllib_request.Request(
            "https://www.bing.com/ttranslatev3?isVertical=1&&IG=%s&IID=translator.5028" % ig,
            data=body,
            headers={
                "User-Agent": _FREE_UA,
                "Content-Type": "application/x-www-form-urlencoded",
                "Referer": "https://www.bing.com/translator",
            }
        )
        raw = opener.open(req, timeout=5.5).read().decode("utf-8", "ignore")
        data = json.loads(raw)
        if isinstance(data, dict) and data.get("statusCode") in (401, 403, 429):
            if attempt == 0:
                continue
            raise RuntimeError("Bing HTTP %s" % data.get("statusCode"))
        if not isinstance(data, list) or not data:
            if attempt == 0:
                continue
            raise RuntimeError("Bing invalid response")
        tr_all = _to_text(((data[0].get("translations") or [{}])[0]).get("text", "")).strip()
        if not tr_all:
            if attempt == 0:
                continue
            return None
        if len(texts) == 1:
            cleaned = re.sub(r"^\[\[0\]\]\s*", "", tr_all).strip()
            return [cleaned] if _is_valid_free_output(texts[0], cleaned, target_lang) else None
        matches = list(re.finditer(r"\[\[(\d+)\]\]\s*", tr_all))
        if not matches:
            return None
        parsed = [u""] * len(texts)
        for idx_m, m in enumerate(matches):
            slot = int(m.group(1))
            start_pos = m.end()
            end_pos = matches[idx_m + 1].start() if idx_m + 1 < len(matches) else len(tr_all)
            if 0 <= slot < len(texts):
                parsed[slot] = tr_all[start_pos:end_pos].strip()
        return parsed
    return None


def _call_bing_batch(texts, target_lang, src_lang=""):
    if not texts or _host_is_cooling("www.bing.com"):
        return None
    fl_code = _bing_lang(src_lang, sample_txt=u" ".join(texts[:2]))
    tl_code = _bing_lang(target_lang)
    out = [u""] * len(texts)
    # Chunk up to 2400 chars per Bing request
    cur_idxs = []
    cur_chars = 0
    try:
        for i, txt in enumerate(texts):
            t_s = _to_text(txt).strip()
            if not t_s:
                continue
            if cur_idxs and (cur_chars + len(t_s) > 2200 or len(cur_idxs) >= 8):
                chunk_res = _call_bing_chunk([texts[j] for j in cur_idxs], fl_code, tl_code, target_lang)
                if chunk_res and len(chunk_res) == len(cur_idxs):
                    for k_pos, orig_i in enumerate(cur_idxs):
                        if _is_valid_free_output(texts[orig_i], chunk_res[k_pos], target_lang):
                            out[orig_i] = chunk_res[k_pos]
                cur_idxs = []
                cur_chars = 0
            cur_idxs.append(i)
            cur_chars += len(t_s) + 8
        if cur_idxs:
            chunk_res = _call_bing_chunk([texts[j] for j in cur_idxs], fl_code, tl_code, target_lang)
            if chunk_res and len(chunk_res) == len(cur_idxs):
                for k_pos, orig_i in enumerate(cur_idxs):
                    if _is_valid_free_output(texts[orig_i], chunk_res[k_pos], target_lang):
                        out[orig_i] = chunk_res[k_pos]
        return out if any(out) else None
    except urllib_error.HTTPError as e:
        _mark_host_cooldown("www.bing.com", 120.0 if e.code in (429, 403) else 60.0)
        return None
    except Exception:
        _mark_host_cooldown("www.bing.com", 45.0)
        return None


def _call_google_multiq_batch(texts, target_lang, src_lang=""):
    sl_hint = (src_lang or "").split("-")[0].strip().lower()
    if sl_hint in ("", "auto") or len(sl_hint) > 5:
        sl_hint = ""
    sl_attempts = ["auto"]
    if sl_hint and sl_hint != target_lang.split("-")[0]:
        sl_attempts.append(sl_hint)

    endpoints = [
        ("clients5.google.com", "https://clients5.google.com/translate_a/t?client=dict-chrome-ex&sl=%s&tl=%s"),
        ("translate.googleapis.com", "https://translate.googleapis.com/translate_a/t?client=android&sl=%s&tl=%s"),
        ("translate.googleapis.com", "https://translate.googleapis.com/translate_a/t?client=at&sl=%s&tl=%s"),
    ]
    ctx = _ssl_context()
    out = [u""] * len(texts)

    # Process in chunks <= 2200 URL bytes so POST stays crisp
    chunks = []
    cur = []
    cur_bytes = 0
    for i, t in enumerate(texts):
        t_s = _to_text(t).strip()
        if not t_s:
            continue
        qb = len(urllib_parse.quote(_to_utf8_bytes(t_s)))
        if cur and (cur_bytes + qb > 2200 or len(cur) >= 8):
            chunks.append(cur)
            cur = []
            cur_bytes = 0
        cur.append((i, t_s))
        cur_bytes += qb + 4
    if cur:
        chunks.append(cur)

    for host, tpl in endpoints:
        if _host_is_cooling(host):
            continue
        missing_chunks = []
        for ch in chunks:
            missing_items = [(idx, txt) for (idx, txt) in ch if not out[idx]]
            if missing_items:
                missing_chunks.append(missing_items)
        if not missing_chunks:
            break

        for ch_items in missing_chunks:
            body_str = "&".join(["q=" + urllib_parse.quote(_to_utf8_bytes(txt)) for (_idx, txt) in ch_items])
            body_bytes = body_str.encode("utf-8")
            for sl_try in sl_attempts:
                still_missing = [(idx, txt) for (idx, txt) in ch_items if not out[idx]]
                if not still_missing:
                    break
                cur_body = body_bytes if len(still_missing) == len(ch_items) else "&".join(
                    ["q=" + urllib_parse.quote(_to_utf8_bytes(txt)) for (_idx, txt) in still_missing]
                ).encode("utf-8")
                url = tpl % (sl_try, target_lang)
                try:
                    req = urllib_request.Request(url, data=cur_body, headers={
                        "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
                        "User-Agent": _FREE_UA,
                    })
                    resp = urllib_request.urlopen(req, timeout=4.5, context=ctx) if ctx is not None else urllib_request.urlopen(req, timeout=4.5)
                    data = json.loads(resp.read().decode("utf-8"))
                    parsed = _extract_multiq_list(data, len(still_missing))
                    if parsed:
                        for pos, (orig_idx, orig_txt) in enumerate(still_missing):
                            cand = parsed[pos]
                            if _is_valid_free_output(orig_txt, cand, target_lang):
                                out[orig_idx] = cand
                except urllib_error.HTTPError as e:
                    _mark_host_cooldown(host, 120.0 if e.code in (429, 403) else 60.0)
                    break
                except Exception:
                    _mark_host_cooldown(host, 45.0)
                    break
        if all(out[i] for i, t in enumerate(texts) if _to_text(t).strip()):
            return out
    return out if any(out) else None


def _call_gtx_single(txt, sl_attempts, target_lang, ctx):
    q = urllib_parse.quote(_to_utf8_bytes(txt))
    for host, base in (
        ("translate.google.com", "https://translate.google.com/translate_a/single?client=gtx&sl=%s&tl=%s&dt=t"),
        ("translate.googleapis.com", "https://translate.googleapis.com/translate_a/single?client=gtx&sl=%s&tl=%s&dt=t"),
    ):
        if _host_is_cooling(host):
            continue
        for sl_try in sl_attempts:
            url = base % (sl_try, target_lang)
            try:
                form_body = ("q=" + q).encode("utf-8")
                req = urllib_request.Request(url, data=form_body, headers={
                    "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
                    "User-Agent": _FREE_UA,
                })
                resp = urllib_request.urlopen(req, timeout=4.5, context=ctx) if ctx is not None else urllib_request.urlopen(req, timeout=4.5)
                data = json.loads(resp.read().decode("utf-8"))
                if isinstance(data, list) and data and isinstance(data[0], list):
                    joined = u"".join([_to_text(part[0]) for part in data[0] if part and part[0]])
                    if _is_valid_free_output(txt, joined, target_lang):
                        return joined
            except urllib_error.HTTPError as e:
                _mark_host_cooldown(host, 120.0 if e.code in (429, 403) else 60.0)
                break
            except Exception:
                _mark_host_cooldown(host, 45.0)
                break
    return u""


def _call_mymemory_single(txt, sl_hint, target_lang, ctx):
    host = "api.mymemory.translated.net"
    if _host_is_cooling(host):
        return u""
    mm_pairs = []
    if sl_hint and sl_hint != target_lang.split("-")[0]:
        mm_pairs.append("%s|%s" % (sl_hint, target_lang))
    mm_pairs.append("autodetect|%s" % target_lang)
    mm_chunks = _chunk_text_for_mymemory(txt, max_chars=430)
    for pair in mm_pairs:
        enc_pair = urllib_parse.quote(pair)
        mm_parts = []
        failed_http = False
        for ch_txt in mm_chunks:
            cq = urllib_parse.quote(_to_utf8_bytes(ch_txt))
            mm_url = "https://api.mymemory.translated.net/get?q=%s&langpair=%s" % (cq, enc_pair)
            try:
                req = urllib_request.Request(mm_url, headers={"User-Agent": _FREE_UA, "Accept": "application/json"})
                resp = urllib_request.urlopen(req, timeout=4.5, context=ctx) if ctx is not None else urllib_request.urlopen(req, timeout=4.5)
                mm_data = json.loads(resp.read().decode("utf-8"))
                translated = _to_text((mm_data.get("responseData") or {}).get("translatedText", "")).strip()
                low_t = translated.lower()
                if translated and "mymemory warning" not in low_t and "query length" not in low_t and "invalid language" not in low_t and "please select two distinct" not in low_t:
                    mm_parts.append(translated)
                else:
                    if "mymemory warning" in low_t:
                        _mark_host_cooldown(host, 180.0)
                        failed_http = True
                    mm_parts = []
                    break
            except urllib_error.HTTPError as e:
                _mark_host_cooldown(host, 120.0 if e.code in (429, 403) else 60.0)
                failed_http = True
                mm_parts = []
                break
            except Exception:
                _mark_host_cooldown(host, 45.0)
                failed_http = True
                mm_parts = []
                break
        if failed_http:
            break
        if mm_parts:
            joined_mm = u" ".join(mm_parts).strip()
            if _is_valid_free_output(txt, joined_mm, target_lang):
                return joined_mm
    return u""


def _translate_single_free(text, target_lang, src_lang=""):
    txt = _to_text(text).strip()
    if not txt:
        return u""
    ctx = _ssl_context()
    sl_hint = (src_lang or "").split("-")[0].strip().lower()
    if sl_hint in ("", "auto") or len(sl_hint) > 5:
        sl_hint = ""
    sl_attempts = ["auto"]
    if sl_hint and sl_hint != target_lang.split("-")[0]:
        sl_attempts.append(sl_hint)

    # 1) Google Multi-Q single-item POST (fast 0.09s)
    mq = _call_google_multiq_batch([txt], target_lang, src_lang=src_lang)
    if mq and mq[0]:
        return mq[0]

    # 2) Bing AI Translator (independent LLM engine, immune to Google blocks)
    bg = _call_bing_batch([txt], target_lang, src_lang=src_lang)
    if bg and bg[0]:
        return bg[0]

    # 3) MyMemory (%7C URL-encoded)
    mm_out = _call_mymemory_single(txt, sl_hint, target_lang, ctx)
    if mm_out:
        return mm_out

    # 4) Google gtx POST fallback
    gtx_out = _call_gtx_single(txt, sl_attempts, target_lang, ctx)
    if gtx_out:
        return gtx_out

    # 5) If every host was cooling down simultaneously, clear cooldowns once and retry Bing + Google
    _clear_host_cooldowns()
    bg2 = _call_bing_batch([txt], target_lang, src_lang=src_lang)
    if bg2 and bg2[0]:
        return bg2[0]
    mq2 = _call_google_multiq_batch([txt], target_lang, src_lang=src_lang)
    if mq2 and mq2[0]:
        return mq2[0]

    raise RuntimeError("Free translation network error")


def _translate_texts_free_list(texts, target_lang, src_lang=""):
    n = len(texts)
    if not n:
        return [], "Free Auto (No Key)"
    out = [u""] * n
    engine_used = "Free Auto (No Key)"

    # Prefer Bing AI LLM first when target is non-trivial cinema text (natural Arabic), fallback immediately to Google Multi-Q
    bing_res = _call_bing_batch(texts, target_lang, src_lang=src_lang)
    if bing_res:
        for i in range(n):
            if bing_res[i]:
                out[i] = bing_res[i]
        engine_used = "AI Bing (Free)"

    missing_idxs = [i for i in range(n) if _to_text(texts[i]).strip() and not out[i]]
    if missing_idxs:
        g_texts = [texts[i] for i in missing_idxs]
        g_res = _call_google_multiq_batch(g_texts, target_lang, src_lang=src_lang)
        if g_res:
            for pos, orig_i in enumerate(missing_idxs):
                if g_res[pos]:
                    out[orig_i] = g_res[pos]
            if not bing_res:
                engine_used = "Free Auto (No Key)"

    # Any stubborn single string left? Try single-item fallback (MyMemory / gtx)
    still_missing = [i for i in range(n) if _to_text(texts[i]).strip() and not out[i]]
    for orig_i in still_missing:
        try:
            cand = _translate_single_free(texts[orig_i], target_lang, src_lang=src_lang)
            if cand:
                out[orig_i] = cand
        except Exception:
            pass

    return out, engine_used


def _translate_free_no_key(target_lang, title, short_desc, ext_desc, src_lang=""):
    t_str = _to_text(title).strip()
    s_str = _to_text(short_desc).strip()
    e_str = _to_text(ext_desc).strip()

    same_s_e = bool(s_str and e_str and (s_str == e_str or e_str.startswith(s_str[:45])))
    same_t_s = bool(t_str and s_str and s_str == t_str)

    keys = []
    vals = []
    if t_str:
        keys.append("title")
        vals.append(t_str)
    if s_str and not same_t_s and not same_s_e:
        keys.append("short")
        vals.append(s_str)
    if e_str:
        keys.append("ext")
        vals.append(e_str)
    elif s_str and same_s_e:
        keys.append("short")
        vals.append(s_str)

    if not vals:
        return {"title": u"", "short_desc": u"", "ext_desc": u"", "engine": "Empty", "cached": True}

    tr_vals, engine_used = _translate_texts_free_list(vals, target_lang, src_lang=src_lang)
    results_box = {"title": u"", "short": u"", "ext": u""}
    for k, v in zip(keys, tr_vals):
        results_box[k] = v

    t_out = results_box["title"]
    e_out = results_box["ext"]
    if same_t_s:
        s_out = t_out
    elif same_s_e and e_out:
        s_out = e_out
    else:
        s_out = results_box["short"]

    # Strict failure check: NEVER stamp engine on completely untranslated events even when short_desc is empty!
    has_any = any([
        bool(t_str and t_out),
        bool(s_str and s_out),
        bool(e_str and e_out),
    ])
    if not has_any:
        raise RuntimeError("Free translation network error")

    return {
        "title": t_out or t_str,
        "short_desc": s_out or (e_out if same_s_e else s_str),
        "ext_desc": e_out or (s_out if same_s_e else e_str),
        "engine": engine_used,
        "cached": False,
    }


def _translate_free_batch(target_lang, missing_items, src_lang=""):
    out_map = {}
    if not missing_items:
        return out_map

    # Process up to 4 events per single batch HTTP call (zero multi-thread burst rate-limiting!)
    for start in range(0, len(missing_items), 4):
        group = missing_items[start:start + 4]
        group_sl = (group[0][1].get("src_lang") or src_lang) if group else src_lang
        flat_vals = []
        val_to_idx = {}
        specs = []
        for item_id, ev in group:
            t_str = _to_text(ev.get("title", "")).strip()
            s_str = _to_text(ev.get("short", "")).strip()
            e_str = _to_text(ev.get("ext", "")).strip()
            same_s_e = bool(s_str and e_str and (s_str == e_str or e_str.startswith(s_str[:45])))
            same_t_s = bool(t_str and s_str and s_str == t_str)

            def _reg(txt):
                if not txt:
                    return -1
                if txt in val_to_idx:
                    return val_to_idx[txt]
                pos = len(flat_vals)
                val_to_idx[txt] = pos
                flat_vals.append(txt)
                return pos

            ti = _reg(t_str)
            si = ti if same_t_s else (-1 if same_s_e else _reg(s_str))
            ei = _reg(e_str) if e_str else (_reg(s_str) if same_s_e else -1)
            specs.append((item_id, ev, t_str, s_str, e_str, same_s_e, ti, si, ei))

        if not flat_vals:
            continue

        tr_vals, engine_used = _translate_texts_free_list(flat_vals, target_lang, src_lang=group_sl)
        for item_id, ev, t_str, s_str, e_str, same_s_e, ti, si, ei in specs:
            t_out = tr_vals[ti] if (ti >= 0 and ti < len(tr_vals)) else u""
            e_out = tr_vals[ei] if (ei >= 0 and ei < len(tr_vals)) else u""
            s_out = (e_out if (same_s_e and e_out) else (tr_vals[si] if (si >= 0 and si < len(tr_vals)) else u""))
            has_any = any([
                bool(t_str and t_out),
                bool(s_str and s_out),
                bool(e_str and e_out),
            ])
            if has_any:
                out_map[item_id] = {
                    "title": t_out or t_str,
                    "short_desc": s_out or (e_out if same_s_e else s_str),
                    "ext_desc": e_out or (s_out if same_s_e else e_str),
                    "engine": engine_used,
                    "cached": False,
                }
            else:
                # Per-event individual retry before giving up
                try:
                    ev_sl = ev.get("src_lang") or group_sl
                    out_map[item_id] = _translate_free_no_key(target_lang, t_str, s_str, e_str, src_lang=ev_sl)
                except Exception:
                    pass
    return out_map


def _translate_ai_batch(cfg, provider, api_key, target_lang, missing_items):
    model = cfg.get("model") or PROVIDERS.get(provider, {}).get("default_model", "gemini-2.5-flash")
    lang_label = get_language_name(target_lang)
    payload_items = []
    for item_id, ev in missing_items:
        payload_items.append({
            "id": item_id,
            "title": _to_text(ev.get("title", "")),
            "short_desc": _to_text(ev.get("short", "")),
            "ext_desc": _to_text(ev.get("ext", "")),
        })

    prompt = (
        "You are an expert cinema & TV broadcast EPG translator. Translate ALL TV program entries below naturally, fluently, and idiomatically into %s.\n"
        "Rules:\n"
        "1. Translate movie/series titles accurately (use recognized official cinema/TV title in %s when well-known, not awkward literal words).\n"
        "2. Translate descriptions in natural journalistic broadcast style, preserving genres, director/cast names cleanly.\n"
        "3. Identify and output 'english_title' (official English IMDb/TMDB title of the film or series, or '' if non-media/unknown) and 4-digit 'year' (or '').\n"
        "4. Return ONLY a valid JSON array (no markdown) where every element preserves exact 'id' and has keys: id, english_title, year, title, short_desc, ext_desc.\n"
        "Input JSON Array:\n%s"
    ) % (lang_label, lang_label, json.dumps(payload_items, ensure_ascii=False))

    if provider == "gemini":
        url = "https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent?key=%s" % (model, api_key)
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.15}
        }
        data = _http_post_json(url, payload, timeout=28)
        text = data["candidates"][0]["content"]["parts"][0]["text"]
    else:
        endpoint = cfg.get("custom_endpoint", "") if provider == "custom" else PROVIDERS[provider]["endpoint"]
        if not endpoint:
            raise ValueError("Missing custom endpoint URL")
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": "You are an expert cinema and TV broadcast EPG translator. Output ONLY valid JSON array."},
                {"role": "user", "content": prompt}
            ],
            "temperature": 0.15
        }
        headers = {"Authorization": "Bearer %s" % api_key}
        data = _http_post_json(endpoint, payload, headers=headers, timeout=28)
        text = data["choices"][0]["message"]["content"]

    parsed = _extract_json_value(text)
    if isinstance(parsed, dict):
        parsed = parsed.get("items") or parsed.get("translations") or [parsed]
    if not isinstance(parsed, list):
        raise ValueError("Batch JSON array expected from AI provider")

    by_id = {}
    for pos, obj in enumerate(parsed):
        if not isinstance(obj, dict):
            continue
        obj_id = obj.get("id", pos)
        by_id[str(obj_id)] = obj

    engine_name = "%s AI (%s)" % (PROVIDERS.get(provider, {}).get("label", provider), model)
    out_map = {}
    for pos, (item_id, ev) in enumerate(missing_items):
        obj = by_id.get(str(item_id)) or (parsed[pos] if pos < len(parsed) and isinstance(parsed[pos], dict) else {})
        out_map[item_id] = {
            "title": _to_text(obj.get("title", ev.get("title", ""))).strip() or _to_text(ev.get("title", "")),
            "short_desc": _to_text(obj.get("short_desc", ev.get("short", ""))).strip(),
            "ext_desc": _to_text(obj.get("ext_desc", ev.get("ext", ""))).strip(),
            "ai_english_title": _to_text(obj.get("english_title", "")).strip(),
            "ai_year": _to_text(obj.get("year", "")).strip()[:4],
            "engine": engine_name,
            "cached": False,
        }
    return out_map


def translate_epg_batch(cfg, events, src_lang=""):
    if not events:
        return []
    target_lang = cfg.get("target_lang", "ar")
    use_cache = bool(cfg.get("cache_enabled", True))
    batch_limit = max(1, min(10, int(cfg.get("batch_size", 8) or 8)))
    provider, api_key, use_free, mode_tag = _resolve_mode(cfg)

    results = [None] * len(events)
    missing = []
    for idx, ev in enumerate(events[:batch_limit]):
        title_t = _to_text(ev.get("title", "")).strip()
        short_t = _to_text(ev.get("short", "")).strip()
        ext_t = _to_text(ev.get("ext", "")).strip()
        if not title_t and not short_t and not ext_t:
            results[idx] = {"title": u"", "short_desc": u"", "ext_desc": u"", "engine": "Empty", "cached": True}
            continue
        if use_cache:
            cached = get_cached_translation(cfg, title_t, short_t, ext_t)
            if cached is not None:
                results[idx] = cached
                continue
        missing.append((idx, {"title": title_t, "short": short_t, "ext": ext_t, "src_lang": ev.get("src_lang") or src_lang}))

    if not missing:
        return [r or {"title": u"", "short_desc": u"", "ext_desc": u"", "engine": "Cache", "cached": True} for r in results]

    if use_free:
        translated_map = _translate_free_batch(target_lang, missing, src_lang=src_lang)
    else:
        if not api_key:
            raise ValueError("MISSING_API_KEY")
        try:
            translated_map = _translate_ai_batch(cfg, provider, api_key, target_lang, missing)
        except Exception:
            if cfg.get("fallback_free_no_key", True):
                translated_map = _translate_free_batch(target_lang, missing, src_lang=src_lang)
                mode_tag = "free"
            else:
                raise

    to_cache = []
    for idx, ev in missing:
        res = translated_map.get(idx)
        if res is None:
            results[idx] = {"title": ev["title"], "short_desc": ev["short"], "ext_desc": ev["ext"], "engine": "EPG (Offline)", "cached": False}
            continue
        results[idx] = res
        if use_cache and not _is_untranslated_identical(
            ev["title"], ev["short"], ev["ext"],
            res.get("title", ""), res.get("short_desc", ""), res.get("ext_desc", ""),
            target_lang
        ):
            to_cache.append({
                "text_md5": _event_md5(ev["title"], ev["short"], ev["ext"]),
                "orig": ev,
                "result": res,
            })

    if use_cache and to_cache:
        _save_cached_batch(mode_tag, target_lang, to_cache)

    return [r or {"title": u"", "short_desc": u"", "ext_desc": u"", "engine": mode_tag, "cached": False} for r in results]

def translate_epg_event(cfg, title, short_desc, ext_desc):
    batch_res = translate_epg_batch(cfg, [{"title": title, "short": short_desc, "ext": ext_desc}])
    return batch_res[0]
