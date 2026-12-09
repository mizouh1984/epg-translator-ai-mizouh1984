# -*- coding: utf-8 -*-
# Persistent JSON configuration for Epg translator ai mizouh1984

import json
import os
from . import PLUGIN_VERSION, GITHUB_OWNER, GITHUB_REPO, GITHUB_BRANCH

CONFIG_FILE = "/etc/enigma2/epgtranslator_ai.json"
CACHE_FILE = "/etc/enigma2/epgtranslator_cache.json"

DEFAULT_CONFIG = {
    "provider": "gemini",
    "model": "gemini-2.5-flash",
    "custom_endpoint": "https://api.openai.com/v1/chat/completions",
    "api_keys": {
        "gemini": "",
        "groq": "",
        "openai": "",
        "deepseek": "",
        "openrouter": "",
        "custom": ""
    },
    "target_lang": "ar",
    "ui_lang": "ar",
    "auto_update_check": True,
    "arabic_reshaping": True,
    "cache_enabled": True,
    "github_owner": "mizouh1984",
    "github_repo": "epg-translator-ai-mizouh1984",
    "github_branch": "main",
    "installed_version": "1.0.1"
}

def load_config():
    cfg = dict(DEFAULT_CONFIG)
    cfg["api_keys"] = dict(DEFAULT_CONFIG["api_keys"])
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r") as f:
                data = json.load(f)
            if isinstance(data, dict):
                for k, v in data.items():
                    if k == "api_keys" and isinstance(v, dict):
                        cfg["api_keys"].update(v)
                    else:
                        cfg[k] = v
        except Exception:
            pass
    cfg["installed_version"] = PLUGIN_VERSION
    return cfg

def save_config(cfg):
    try:
        folder = os.path.dirname(CONFIG_FILE)
        if not os.path.exists(folder):
            os.makedirs(folder)
        with open(CONFIG_FILE, "w") as f:
            json.dump(cfg, f, indent=2, ensure_ascii=False)
        return True
    except Exception:
        return False
