# -*- coding: utf-8 -*-
# Dual-mode EPG translation engine:
# 1) Works WITHOUT any API key using Free Auto Mode (Google GTX + MyMemory fallback)
# 2) Works WITH API keys (Gemini, Groq, OpenAI, DeepSeek, OpenRouter, Custom)
# Python 2.7 and Python 3.x compatible using standard library only.

import hashlib
import json
import os
import ssl

try:
    import urllib.request as urllib_request
    import urllib.error as urllib_error
    import urllib.parse as urllib_parse
except ImportError:
    import urllib2 as urllib_request
    import urllib2 as urllib_error
    import urllib as urllib_parse

from .config_manager import CACHE_FILE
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

def _ssl_context():
    try:
        return ssl.create_default_context()
    except Exception:
        return None

def _http_get_json(url, timeout=15):
    req = urllib_request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) EpgTranslatorAIMizouh1984/1.0.3"
    })
    ctx = _ssl_context()
    resp = urllib_request.urlopen(req, timeout=timeout, context=ctx) if ctx is not None else urllib_request.urlopen(req, timeout=timeout)
    return json.loads(resp.read().decode("utf-8"))

def _http_post_json(url, payload, headers=None, timeout=25):
    body = json.dumps(payload).encode("utf-8")
    req_headers = {
        "Content-Type": "application/json",
        "User-Agent": "EpgTranslatorAIMizouh1984/1.0.3"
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

def _cache_key(mode_tag, target_lang, title, short_desc, ext_desc):
    raw = u"%s|%s|%s|%s|%s" % (mode_tag, target_lang, title or "", short_desc or "", ext_desc or "")
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]

def _load_cache():
    if not os.path.exists(CACHE_FILE):
        return {}
    try:
        with open(CACHE_FILE, "r") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except Exception:
        return {}

def _save_cache(cache):
    try:
        if len(cache) > 500:
            keys = list(cache.keys())[-300:]
            cache = dict((k, cache[k]) for k in keys)
        with open(CACHE_FILE, "w") as f:
            json.dump(cache, f, ensure_ascii=False)
    except Exception:
        pass

def get_cached_translation(cfg, title, short_desc, ext_desc):
    if not cfg.get("cache_enabled", True):
        return None
    target_lang = cfg.get("target_lang", "ar")
    provider = cfg.get("provider", "gemini")
    api_key = cfg.get("api_keys", {}).get(provider, "").strip()
    mode_tag = provider if (provider != "free" and api_key) else "free"
    cache = _load_cache()
    key_id = _cache_key(mode_tag, target_lang, title, short_desc, ext_desc)
    return cache.get(key_id)

def _extract_json_block(text):
    cleaned = (text or "").strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if len(lines) >= 3:
            cleaned = "\n".join(lines[1:-1]).strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end > start:
        cleaned = cleaned[start:end + 1]
    return json.loads(cleaned)

def _translate_single_free(text, target_lang):
    txt = (text or "").strip()
    if not txt:
        return ""
    if isinstance(txt, bytes):
        txt = txt.decode("utf-8", errors="ignore")
    q = urllib_parse.quote(txt.encode("utf-8"))
    url = "https://translate.googleapis.com/translate_a/single?client=gtx&sl=auto&tl=%s&dt=t&q=%s" % (target_lang, q)
    try:
        data = _http_get_json(url, timeout=12)
        if isinstance(data, list) and data and isinstance(data[0], list):
            return u"".join([part[0] for part in data[0] if part and part[0]])
    except Exception:
        pass
    # Secondary keyless fallback (MyMemory)
    try:
        mm_url = "https://api.mymemory.translated.net/get?q=%s&langpair=en|%s" % (q[:1400], target_lang)
        mm_data = _http_get_json(mm_url, timeout=12)
        translated = mm_data.get("responseData", {}).get("translatedText", "")
        if translated:
            return translated
    except Exception:
        pass
    raise RuntimeError("Free translation network error")

def _translate_free_no_key(target_lang, title, short_desc, ext_desc):
    t_title = _translate_single_free(title, target_lang) if title else ""
    t_short = _translate_single_free(short_desc, target_lang) if short_desc else ""
    t_ext = _translate_single_free(ext_desc, target_lang) if ext_desc else ""
    return {
        "title": t_title,
        "short_desc": t_short,
        "ext_desc": t_ext,
        "engine": "Free Auto (No Key)"
    }

def translate_epg_event(cfg, title, short_desc, ext_desc):
    target_lang = cfg.get("target_lang", "ar")
    use_cache = bool(cfg.get("cache_enabled", True))
    provider = cfg.get("provider", "gemini")
    api_key = cfg.get("api_keys", {}).get(provider, "").strip()
    use_free = (provider == "free") or (not api_key and bool(cfg.get("fallback_free_no_key", True)))
    mode_tag = "free" if use_free else provider

    key_id = _cache_key(mode_tag, target_lang, title, short_desc, ext_desc)
    if use_cache:
        cache = _load_cache()
        if key_id in cache:
            return cache[key_id]

    if use_free:
        result = _translate_free_no_key(target_lang, title, short_desc, ext_desc)
    else:
        if not api_key:
            raise ValueError("MISSING_API_KEY")
        model = cfg.get("model") or PROVIDERS.get(provider, {}).get("default_model", "gemini-2.5-flash")
        lang_label = get_language_name(target_lang)
        prompt = (
            "Translate the following TV Electronic Program Guide (EPG) metadata naturally and accurately into %s.\n"
            "Return ONLY valid JSON with exact keys: title, short_desc, ext_desc.\n"
            "Input:\n"
            "title: %s\n"
            "short_desc: %s\n"
            "ext_desc: %s"
        ) % (lang_label, title or "", short_desc or "", ext_desc or "")

        try:
            if provider == "gemini":
                url = "https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent?key=%s" % (model, api_key)
                payload = {
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {"responseMimeType": "application/json"}
                }
                data = _http_post_json(url, payload)
                text = data["candidates"][0]["content"]["parts"][0]["text"]
                parsed = _extract_json_block(text)
            else:
                endpoint = cfg.get("custom_endpoint", "") if provider == "custom" else PROVIDERS[provider]["endpoint"]
                if not endpoint:
                    raise ValueError("Missing custom endpoint URL")
                payload = {
                    "model": model,
                    "messages": [
                        {"role": "system", "content": "You are a professional TV EPG broadcast translator. Output JSON only."},
                        {"role": "user", "content": prompt}
                    ],
                    "temperature": 0.2
                }
                headers = {"Authorization": "Bearer %s" % api_key}
                data = _http_post_json(endpoint, payload, headers=headers)
                text = data["choices"][0]["message"]["content"]
                parsed = _extract_json_block(text)

            result = {
                "title": parsed.get("title", title or ""),
                "short_desc": parsed.get("short_desc", short_desc or ""),
                "ext_desc": parsed.get("ext_desc", ext_desc or ""),
                "engine": "%s (%s)" % (PROVIDERS.get(provider, {}).get("label", provider), model)
            }
        except Exception:
            if cfg.get("fallback_free_no_key", True):
                result = _translate_free_no_key(target_lang, title, short_desc, ext_desc)
            else:
                raise

    if use_cache and (result.get("title") or result.get("ext_desc")):
        cache = _load_cache()
        cache[key_id] = result
        _save_cache(cache)

    return result
