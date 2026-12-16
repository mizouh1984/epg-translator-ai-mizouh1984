# -*- coding: utf-8 -*-
# MizouPoster Converter for third-party Enigma2 skins
# Reads cached TMDB/IMDb posters and official English titles directly from /etc/enigma2/epg_cache.db
# Usage in skin.xml:
#   <widget source="session.Event_Now" render="MizouPosterPixmap" position="x,y" size="220,330" zPosition="2" alphatest="blend">
#       <convert type="MizouPoster">Poster</convert>
#   </widget>
#   Modes: Poster (default path), Title, Year, Rating, Info, Overview, All

import json
import os
import re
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
_CFG_CACHE = {
    "ts": 0.0,
    "target_lang": "ar",
    "poster_dir": "auto",
    "poster_export_path": "/tmp/poster",
    "poster_display_mode": "osd",
    "tmdb_enabled": True,
}
_MEM_CACHE = {}

_PREFIX_RE = re.compile(
    r"^(?:film|serial|seri[aá]l|serija|premi[eé]r[eëaáă]?|ekskluzive|ekskluzivno|dokumentar|dokumentarac|dokument|"
    r"aksion|akcija|komedi|komedija|dram[eëaă]|triller|animacion|cin[eé]ma|s[eé]rie)\s*[:\-]\s+",
    re.IGNORECASE | re.UNICODE
)
_BRACKET_RE = re.compile(
    r"[\[\(]\s*(?:hd|fhd|uhd|4k|sd|3d|sub|dub|live|direkt|u[zž]ivo|na[zž]ivo|[zž]iv[eě]|"
    r"[iî]n\s*direct|en\s*direct|rts|ov|omu|vf|vm|vost|vostfr|ap|r|"
    r"premi[eé]r[eëaáă]?|premijera|ekskluzive|ekskluzivno|ritransmetim|repriza|repr[ií]za|reluare|"
    r"rediffusion|in[eé]dit|replay|repeat|novinka|novo|new|hd\+?|\-?\d{1,2}\+?|1[0-9]{3}|20[0-9]{2})\s*[\]\)]",
    re.IGNORECASE | re.UNICODE
)
_SEASON_EP_RE = re.compile(
    r"\b(?:s\d{1,2}\s*e\d{1,3}|sezoni\s*\d+|sezona\s*\d+|sezonul\s*\d+|season\s*\d+|saison\s*\d+|"
    r"episodi\s*\d+|epizoda\s*\d+|epiz[oó]da\s*\d+|episodul\s*\d+|[eé]pisode\s*\d+|ep\.?\s*\d+|s\d{1,2})\b",
    re.IGNORECASE | re.UNICODE
)
_YEAR_TAIL_RE = re.compile(r"(?:[\(\[\s\-·]+)((?:19|20)\d{2})(?:[\)\]\s]*)$")
_ORIG_MARKER_RE = re.compile(
    u"(?:titulli\s+origjinal|titulli\s+original|originalni\s+naziv|izvorni\s+naziv|"
    u"originalni\s+naslov|izvorni\s+naslov|orig\.?\s+naziv|orig\.?\s+naslov|"
    u"p[oôů]vodn[ýí]\s+n[aá]z[eo]v|origin[aá]ln[ýí]\s+n[aá]z[eo]v|"
    u"titlul?\s+original|titre\s+original|original\s+title|orig\.?\s+title)\s*[:\-=]\s*([^\n\r;|•·—]+)",
    re.IGNORECASE | re.UNICODE
)


def _to_u(val):
    if val is None:
        return u""
    if isinstance(val, bytes):
        try:
            return val.decode("utf-8", errors="ignore")
        except Exception:
            return str(val)
    return val


def _to_e2_str(val):
    txt = _to_u(val)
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
            _CFG_CACHE["poster_dir"] = str(data.get("poster_dir", "auto") or "auto")
            _CFG_CACHE["poster_export_path"] = str(data.get("poster_export_path", "/tmp/poster") or "/tmp/poster")
            _CFG_CACHE["poster_display_mode"] = str(data.get("poster_display_mode", "osd") or "osd").strip().lower()
            _CFG_CACHE["tmdb_enabled"] = bool(data.get("tmdb_enabled", True))
    except Exception:
        pass
    return _CFG_CACHE


def _clean_title(raw_title):
    t = re.sub(r"\s+", " ", _to_u(raw_title).strip()).strip()
    if not t:
        return u""
    t = _PREFIX_RE.sub("", t).strip()
    for _ in range(4):
        prev = t
        t = _BRACKET_RE.sub(" ", t)
        t = _SEASON_EP_RE.sub(" ", t)
        t = re.sub(r"\s+", " ", t).strip(" -|:/·•,")
        if t == prev:
            break
    m = _YEAR_TAIL_RE.search(t)
    if m and len(t[:m.start()].strip(" -|:/·•,")) >= 2:
        t = t[:m.start()].strip(" -|:/·•,")
    return t if len(t) >= 2 else _to_u(raw_title).strip()


def _extract_orig(short_d, ext_d):
    for blk in (_to_u(short_d), _to_u(ext_d)):
        if not blk:
            continue
        m = _ORIG_MARKER_RE.search(blk)
        if m:
            cand = m.group(1).strip().split(". ")[0].strip(".,;:/- \"'")
            cand = _clean_title(cand)
            if 2 <= len(cand) <= 90:
                return cand
    return u""


def _find_local_poster(names, cfg, event_id=0):
    dirs = []
    exp = str(cfg.get("poster_export_path", "/tmp/poster") or "/tmp/poster").strip()
    if exp and exp.lower() not in ("same", "none", "off"):
        dirs.append(exp)
    pref = str(cfg.get("poster_dir", "auto") or "auto").strip()
    if pref and pref.lower() != "auto" and pref not in dirs:
        dirs.append(pref)
    for d in ("/tmp/poster", "/media/hdd/poster", "/media/usb/poster", "/media/hdd/xtraEvent/poster", "/media/usb/xtraEvent/poster"):
        if d not in dirs:
            dirs.append(d)
    cand_names = []
    try:
        eid_int = int(event_id or 0)
    except Exception:
        eid_int = 0
    if eid_int > 0:
        cand_names.append(str(eid_int))
    for nm in (names or []):
        if nm and nm not in cand_names:
            cand_names.append(nm)
    for d in dirs:
        if not os.path.isdir(d):
            continue
        for name in cand_names:
            n = re.sub(r'[\\/:*?"<>|]+', "", _to_u(name).strip()).strip(". ")
            if not n:
                continue
            for ext in (".jpg", ".jpeg", ".png"):
                p = os.path.join(d, n + ext)
                try:
                    if os.path.exists(p) and os.path.getsize(p) > 256:
                        return p
                except Exception:
                    pass
    return ""


def _lookup_cached_record(title, short_d, ext_d, event_id=0):
    cfg = _load_cfg()
    clean_t = _clean_title(title)
    orig_t = _extract_orig(short_d, ext_d)
    if not clean_t and not orig_t and not event_id:
        return {}

    mem_k = u"%s|%s|%s|%s" % (event_id or 0, clean_t.lower(), orig_t.lower(), cfg.get("target_lang", "ar"))
    cached_hit = _MEM_CACHE.get(mem_k)
    if cached_hit is not None:
        return cached_hit

    res = {}
    cands = [x for x in (orig_t, clean_t, title) if x]
    if sqlite3 is not None and os.path.exists(_DB_FILE):
        try:
            conn = sqlite3.connect(_DB_FILE, timeout=0.35)
            try:
                for cand in cands:
                    cl = cand.lower()
                    row = conn.execute(
                        """SELECT english_title, target_title, target_overview, english_overview,
                                  poster_file, year, rating, source
                           FROM tmdb_cache
                           WHERE found = 1
                             AND (LOWER(clean_title) = ? OR LOWER(clean_title) LIKE ? OR LOWER(english_title) = ?)
                           ORDER BY updated_at DESC LIMIT 1""",
                        (cl, u"%|" + cl, cl)
                    ).fetchone()
                    if row:
                        eng, trg, trg_ov, eng_ov, pfile, yr, rating, src = row
                        if not pfile or not os.path.exists(pfile):
                            pfile = _find_local_poster([eng, trg, cand], cfg, event_id=event_id)
                        elif event_id:
                            exp_p = _find_local_poster([eng, trg, cand], cfg, event_id=event_id)
                            if exp_p:
                                pfile = exp_p
                        res = {
                            "english_title": _to_u(eng),
                            "target_title": _to_u(trg),
                            "overview": _to_u(trg_ov or eng_ov),
                            "poster_file": _to_e2_str(pfile) if (pfile and os.path.exists(pfile)) else "",
                            "year": _to_u(yr),
                            "rating": _to_u(rating),
                            "source": _to_u(src or "TMDB"),
                        }
                        break
            finally:
                conn.close()
        except Exception:
            pass

    if not res:
        local_p = _find_local_poster(cands, cfg, event_id=event_id)
        if local_p:
            res = {"english_title": orig_t or clean_t, "poster_file": _to_e2_str(local_p)}

    if res:
        if len(_MEM_CACHE) > 64:
            _MEM_CACHE.clear()
        _MEM_CACHE[mem_k] = res
    return res


class MizouPoster(Converter):
    def __init__(self, type):
        Converter.__init__(self, type)
        self.mode = (type or "Poster").strip()

    def _read_event(self):
        ev = getattr(self.source, "event", None)
        if ev is None:
            return u"", u"", u"", 0
        try:
            title = _to_u(ev.getEventName() or "")
            short_d = _to_u(ev.getShortDescription() or "")
            ext_d = _to_u(ev.getExtendedDescription() or "")
            try:
                ev_id = int(ev.getEventId() or 0)
            except Exception:
                ev_id = 0
            return title, short_d, ext_d, ev_id
        except Exception:
            return u"", u"", u"", 0

    @cached
    def getText(self):
        title, short_d, ext_d, ev_id = self._read_event()
        if not title and not ev_id:
            return ""
        rec = _lookup_cached_record(title, short_d, ext_d, event_id=ev_id)
        m = self.mode.lower()
        if m in ("", "poster", "posterpath", "path"):
            return rec.get("poster_file", "")
        if not rec:
            return ""
        if m == "title":
            return _to_e2_str(rec.get("target_title") or rec.get("english_title") or _clean_title(title))
        if m in ("english", "orig", "original"):
            return _to_e2_str(rec.get("english_title") or _clean_title(title))
        if m == "year":
            return _to_e2_str(rec.get("year", ""))
        if m == "rating":
            return _to_e2_str(rec.get("rating", ""))
        if m in ("overview", "desc"):
            return _to_e2_str(rec.get("overview", ""))
        if m == "info":
            parts = [rec.get("english_title") or "", rec.get("year") or "", (u"★ %s" % rec["rating"]) if rec.get("rating") else ""]
            return _to_e2_str(u" · ".join([p for p in parts if p]))
        if m == "all":
            head = rec.get("target_title") or rec.get("english_title") or _clean_title(title)
            meta = u" · ".join([p for p in (rec.get("year"), (u"★ %s" % rec["rating"]) if rec.get("rating") else "") if p])
            return _to_e2_str(u"%s (%s)" % (head, meta) if meta else head)
        return rec.get("poster_file", "")

    text = property(getText)
