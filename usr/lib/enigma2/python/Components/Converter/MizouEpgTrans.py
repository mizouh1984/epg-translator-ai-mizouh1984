# -*- coding: utf-8 -*-
# MizouEpgTrans Converter for third-party Enigma2 skins
# Reads pre-translated EPG titles & descriptions instantly (0ms) from /etc/enigma2/epg_cache.db
# Usage in skin.xml:
#   <widget source="session.Event_Now" render="Label" position="x,y" size="w,h" font="Regular;24">
#       <convert type="MizouEpgTrans">Full</convert>
#   </widget>
#   Modes: Title, Short, Ext, Full (default), Engine

import hashlib
import json
import os
import sys
import time

try:
    import sqlite3
except Exception:
    sqlite3 = None

from Components.Converter.Converter import Converter
from Components.Element import cached

_PY2 = sys.version_info[0] < 3
_DB_FILE = "/etc/enigma2/epg_cache.db"
_CFG_FILE = "/etc/enigma2/epgtranslator_ai.json"
_CFG_CACHE = {"ts": 0.0, "target_lang": "ar", "arabic_reshaping": False}
_MEM_CACHE = {}


def _to_u(val):
    if val is None:
        return u""
    if isinstance(val, bytes):
        try:
            return val.decode("utf-8", errors="ignore")
        except Exception:
            return str(val)
    return val


def _to_utf8_bytes(val):
    txt = _to_u(val)
    try:
        return txt.encode("utf-8", errors="ignore")
    except Exception:
        return str(txt).encode("utf-8", errors="ignore")


def _format_out(val, cfg):
    txt = _to_u(val)
    if txt and bool(cfg.get("arabic_reshaping", False)):
        try:
            from Plugins.Extensions.EpgTranslatorAIMizouh1984.arabic_shaper import shape_rtl_text
            txt = shape_rtl_text(txt, enabled=True)
        except Exception:
            pass
    if _PY2:
        try:
            return txt.encode("utf-8")
        except Exception:
            return str(txt)
    return txt


def _load_cfg():
    now = time.time()
    if (now - _CFG_CACHE["ts"]) < 5.0:
        return _CFG_CACHE
    _CFG_CACHE["ts"] = now
    try:
        if os.path.exists(_CFG_FILE):
            with open(_CFG_FILE, "r") as f:
                data = json.load(f)
            _CFG_CACHE["target_lang"] = str(data.get("target_lang", "ar") or "ar")
            _CFG_CACHE["arabic_reshaping"] = bool(data.get("arabic_reshaping", False))
    except Exception:
        pass
    return _CFG_CACHE


def _lookup_epg_trans(title, short_d, ext_d, cfg):
    t_s = _to_u(title).strip()
    s_s = _to_u(short_d).strip()
    e_s = _to_u(ext_d).strip()
    if not t_s and not s_s and not e_s:
        return {}
    t_lang = cfg.get("target_lang", "ar")
    text_md5 = hashlib.md5(_to_utf8_bytes(u"%s|%s|%s" % (t_s, s_s, e_s))).hexdigest()
    mem_k = "%s|%s" % (text_md5, t_lang)
    hit = _MEM_CACHE.get(mem_k)
    if hit is not None:
        return hit

    res = {}
    if sqlite3 is not None and os.path.exists(_DB_FILE):
        try:
            conn = sqlite3.connect(_DB_FILE, timeout=0.35)
            try:
                row = conn.execute(
                    """SELECT title_tr, short_tr, ext_tr, engine
                       FROM epg_translations
                       WHERE text_md5 = ? AND target_lang = ?
                       ORDER BY updated_at DESC LIMIT 1""",
                    (text_md5, t_lang)
                ).fetchone()
                if row is None:
                    row = conn.execute(
                        """SELECT title_tr, short_tr, ext_tr, engine
                           FROM epg_translations
                           WHERE text_md5 = ?
                           ORDER BY updated_at DESC LIMIT 1""",
                        (text_md5,)
                    ).fetchone()
                if row:
                    res = {
                        "title": _to_u(row[0]),
                        "short": _to_u(row[1]),
                        "ext": _to_u(row[2]),
                        "engine": _to_u(row[3]),
                    }
            finally:
                conn.close()
        except Exception:
            pass
    if res:
        if len(_MEM_CACHE) > 64:
            _MEM_CACHE.clear()
        _MEM_CACHE[mem_k] = res
    return res


class MizouEpgTrans(Converter):
    def __init__(self, type):
        Converter.__init__(self, type)
        self.mode = (type or "Full").strip()

    def _read_event(self):
        ev = getattr(self.source, "event", None)
        if ev is None:
            return u"", u"", u""
        try:
            title = _to_u(ev.getEventName() or "")
            short_d = _to_u(ev.getShortDescription() or "")
            ext_d = _to_u(ev.getExtendedDescription() or "")
            return title, short_d, ext_d
        except Exception:
            return u"", u"", u""

    @cached
    def getText(self):
        title, short_d, ext_d = self._read_event()
        if not title and not short_d and not ext_d:
            return ""
        cfg = _load_cfg()
        rec = _lookup_epg_trans(title, short_d, ext_d, cfg)
        m = self.mode.lower()
        t_val = rec.get("title") or title
        s_val = rec.get("short") or short_d
        e_val = rec.get("ext") or ext_d
        if m == "title":
            return _format_out(t_val, cfg)
        if m == "short":
            return _format_out(s_val, cfg)
        if m in ("ext", "extended", "desc"):
            return _format_out(e_val or s_val, cfg)
        if m == "engine":
            return _format_out(rec.get("engine") or "Original", cfg)
        # Default: Full
        parts = []
        if t_val:
            parts.append(t_val)
        if s_val and s_val != t_val and not (e_val and e_val.startswith(s_val[:30])):
            parts.append(s_val)
        if e_val and e_val != t_val and e_val != s_val:
            parts.append(e_val)
        return _format_out(u"\n".join(parts), cfg)

    text = property(getText)
