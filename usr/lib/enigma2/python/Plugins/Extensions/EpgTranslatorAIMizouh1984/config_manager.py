# -*- coding: utf-8 -*-
# Persistent JSON configuration for Epg translator ai mizouh1984

import json
import os
from . import PLUGIN_VERSION, OTA_VERSION_URL

CONFIG_FILE = "/etc/enigma2/epgtranslator_ai.json"
KEYS_TXT_FILE = "/etc/enigma2/epgtranslator_keys.txt"
KEYS_ALT_FILE = "/etc/enigma2/epgtranslator/keys.txt"
CACHE_DB_FILE = "/etc/enigma2/epg_cache.db"
CACHE_FILE = CACHE_DB_FILE

DEFAULT_CONFIG = {
    "provider": "gemini",
    "model": "gemini-2.5-flash",
    "custom_endpoint": "https://api.openai.com/v1/chat/completions",
    "api_keys": {
        "free": "",
        "gemini": "",
        "groq": "",
        "openai": "",
        "deepseek": "",
        "openrouter": "",
        "custom": "",
        "tmdb": ""
    },
    "target_lang": "ar",
    "ui_lang": "ar",
    "auto_update_check": True,
    "arabic_reshaping": False,
    "arabic_reshaping_migrated": True,
    "cache_enabled": True,
    "auto_translate_on_zap": True,
    "auto_banner_seconds": 8,
    "zap_delay_seconds": 2,
    "batch_size": 8,
    "skip_same_lang": True,
    "fallback_free_no_key": True,
    "tmdb_enabled": True,
    "sanitize_titles": True,
    "double_ok_secondbar": True,
    "trigger_mode": "auto",
    "auto_hide_infobar": True,
    "sync_with_infobar": True,
    "poster_dir": "auto",
    "poster_export_path": "/tmp/poster",
    "poster_display_mode": "osd",
    "ota_version_url": "",
    "installed_version": "1.1.9"
}

def _load_keys_txt(cfg):
    for path in (KEYS_TXT_FILE, KEYS_ALT_FILE):
        if not os.path.exists(path):
            continue
        try:
            with open(path, "r") as f:
                for raw_line in f:
                    line = raw_line.strip()
                    if not line or line.startswith("#"):
                        continue
                    if "=" in line:
                        k, v = line.split("=", 1)
                        k = k.strip().lower()
                        v = v.strip()
                        if k in cfg["api_keys"] and v:
                            cfg["api_keys"][k] = v
                    elif line.startswith("AIza"):
                        cfg["api_keys"]["gemini"] = line
                    elif line.startswith("gsk_"):
                        cfg["api_keys"]["groq"] = line
                    elif line.startswith("sk-or-"):
                        cfg["api_keys"]["openrouter"] = line
                    elif line.startswith("sk-"):
                        cfg["api_keys"]["openai"] = line
        except Exception:
            pass

def _save_keys_txt(cfg):
    try:
        lines = [
            "# Epg translator ai mizouh1984 - AI & TMDB Keys File",
            "# Path: /etc/enigma2/epgtranslator_keys.txt",
            "# Optional: plugin also works without keys using Free Auto Mode.",
        ]
        for k in ("gemini", "groq", "openai", "deepseek", "openrouter", "custom", "tmdb"):
            lines.append("%s=%s" % (k, cfg.get("api_keys", {}).get(k, "")))
        with open(KEYS_TXT_FILE, "w") as f:
            f.write("\n".join(lines) + "\n")
    except Exception:
        pass

def load_config():
    cfg = dict(DEFAULT_CONFIG)
    cfg["api_keys"] = dict(DEFAULT_CONFIG["api_keys"])
    migrated = False
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r") as f:
                data = json.load(f)
            if isinstance(data, dict):
                for k, v in data.items():
                    if k in ("github_owner", "github_repo", "github_branch"):
                        migrated = True
                        continue
                    if k == "api_keys" and isinstance(v, dict):
                        cfg["api_keys"].update(v)
                    else:
                        cfg[k] = v
                if not data.get("arabic_reshaping_migrated"):
                    cfg["arabic_reshaping"] = False
                    cfg["arabic_reshaping_migrated"] = True
                    migrated = True
        except Exception:
            pass
    _load_keys_txt(cfg)
    cfg["installed_version"] = PLUGIN_VERSION
    if migrated:
        save_config(cfg)
    return cfg

def save_config(cfg):
    try:
        folder = os.path.dirname(CONFIG_FILE)
        if not os.path.exists(folder):
            os.makedirs(folder)
        cfg["arabic_reshaping_migrated"] = True
        with open(CONFIG_FILE, "w") as f:
            json.dump(cfg, f, indent=2, ensure_ascii=False)
        _save_keys_txt(cfg)
        return True
    except Exception:
        return False
