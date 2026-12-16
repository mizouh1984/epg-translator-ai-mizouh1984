# -*- coding: utf-8 -*-
# Smart DigitAlb / Multi-Satellite Title Sanitizer, TMDB Multi-Language Search & Direct Poster Downloader
# 1) clean_digitalb_title: strips [HD], (2023), Premiere, Sezoni, Episodi, [16+], Ritransmetim, etc.
# 2) Multi-language TMDB search: resolves Albanian/European titles (e.g. "Gjahu i Dhelprës") to official tmdb_id ("Foxcatcher")
# 3) Extracts official English title (for PosterX/XtraEvent skins) + localized Arabic/target title & overview
# 4) Downloads w500 JPG poster directly to Enigma2 poster path (/media/hdd/poster, /media/usb/poster, /tmp/poster)
# 5) Caches matches in SQLite epg_cache.db (tmdb_cache table) for instant 0ms hits

import hashlib
import io
import json
import os
import re
import ssl
import threading
import time
import unicodedata

try:
    from PIL import Image as _PILImage
except Exception:
    _PILImage = None

try:
    import sqlite3
except Exception:
    sqlite3 = None

try:
    import urllib.request as urllib_request
    import urllib.parse as urllib_parse
except ImportError:
    import urllib2 as urllib_request
    import urllib as urllib_parse

from .config_manager import CACHE_DB_FILE

_TMDB_LOCK = threading.Lock()
_TMDB_DB_READY = False
_MEM_TMDB_CACHE = {}

_PREFIX_CAT_RE = re.compile(
    r"^(?:film|serial|seri[aá]l|serija|premi[eé]r[eëaáă]?|ekskluzive|ekskluzivno|dokumentar|dokumentarac|dokument|"
    r"aksion|akcija|komedi|komedija|dram[eëaă]|triller|animacion|cin[eé]ma|s[eé]rie)\s*[:\-]\s+",
    re.IGNORECASE | re.UNICODE
)
_BRACKET_NOISE_RE = re.compile(
    r"[\[\(]\s*(?:hd|fhd|uhd|4k|sd|3d|sub|dub|live|direkt|u[zž]ivo|na[zž]ivo|[zž]iv[eě]|"
    r"[iî]n\s*direct|en\s*direct|rts|ov|omu|vf|vm|vost|vostfr|ap|r|"
    r"premi[eé]r[eëaáă]?|premijera|ekskluzive|ekskluzivno|ritransmetim|repriza|repr[ií]za|reluare|"
    r"rediffusion|in[eé]dit|replay|repeat|novinka|novo|new|hd\+?|\-?\d{1,2}\+?|1[0-9]{3}|20[0-9]{2})\s*[\]\)]",
    re.IGNORECASE | re.UNICODE
)
_ANY_AGE_RE = re.compile(r"[\[\(]\s*(?:\-?(?:10|12|14|15|16|18)\+?|ap)\s*[\]\)]", re.IGNORECASE)
_SEASON_EP_RE = re.compile(
    r"\b(?:s\d{1,2}\s*e\d{1,3}|sezoni\s*\d+|sezona\s*\d+|sezonul\s*\d+|s[eé]rie\s*\d+|"
    r"s[eé]ria\s*\d+|season\s*\d+|saison\s*\d+|episodi\s*\d+|epizoda\s*\d+|epiz[oó]da\s*\d+|"
    r"episodul\s*\d+|[eé]pisode\s*\d+|pjesa\s*\d+|partea\s*\d+|partie\s*\d+|part\s*\d+|"
    r"d[ií]l\s*\d+|dio\s*\d+|deo\s*\d+|[cč][aá]st\s*\d+|[cč]as[tť]\s*\d+|"
    r"stafeta\s*\d+|kapitulli\s*\d+|ep\.?\s*\d+|s\d{1,2})\b",
    re.IGNORECASE | re.UNICODE
)
_WORD_NOISE_RE = re.compile(
    r"(?:^|\s|[\-\|\/:·])(?:premi[eé]r[eëaáă]?|premijera|ekskluzive|ekskluzivno|exclusive|"
    r"ritransmetim|repriza|repr[ií]za|reluare|rediffusion|in[eé]dit|replay|re-run|novinka|"
    r"full\s+hd|ultra\s+hd|4k\s+uhd|hd\s+tv|hd)(?=$|\s|[\-\|\/:·])",
    re.IGNORECASE | re.UNICODE
)
_YEAR_RE = re.compile(r"(?:^|[\s\(\[\-,])((?:19|20)\d{2})(?:$|[\s\)\]\-,\.])")
_YEAR_TRAILING_RE = re.compile(r"(?:[\(\[\s\-·]+)((?:19|20)\d{2})(?:[\)\]\s]*)$")
_TRAILING_SEP_RE = re.compile(r"[\s\-\|:\/·•,]+$")
_LEADING_SEP_RE = re.compile(r"^[\s\-\|:\/·•,]+")

_ORIG_TITLE_MARKER_RE = re.compile(
    u"(?:titulli\s+origjinal|titulli\s+original|originalni\s+naziv|izvorni\s+naziv|"
    u"originalni\s+naslov|izvorni\s+naslov|orig\.?\s+naziv|orig\.?\s+naslov|"
    u"оригинални\s+назив|изворни\s+назив|оригинални\s+наслов|"
    u"p[oôů]vodn[ýí]\s+n[aá]z[eo]v|origin[aá]ln[ýí]\s+n[aá]z[eo]v|orig\.?\s+n[aá]z[eo]v|"
    u"titlul?\s+original|denumire\s+original[aă]|nume\s+original|"
    u"titre\s+original|titre\s+d['’]origine|"
    u"original\s+title|orig\.?\s+title|originaltitel|titolo\s+originale|t[íi]tulo\s+original|orijinal\s+ad[ıi])"
    u"\s*[:\-=]\s*([^\n\r;|•·—]+)",
    re.IGNORECASE | re.UNICODE
)
_ORIG_COUNTRY_YEAR_TAIL_RE = re.compile(
    r"(?:,|\(|\[|\/)\s*(?:(?:sad|usa|uk|fra|ger|deu|ita|esp|sui|aus|can|fra|bih|hrv|srb|svk|cze|rou|album?|alb|"
    r"sjedinjene|francuska|velika\s+britanija|italija|njema[cč]ka|nema[cč]ka|[sš]panija|kanada|"
    r"etats-unis|états-unis|royaume-uni|allemagne|italie|espagne|"
    r"19\d{2}|20\d{2}|[A-Z]{2,3})(?:\s*[,\/-]\s*(?:19\d{2}|20\d{2}|[A-Za-zÀ-ž\s]+))*)\s*[\)\]]?\.?\s*$",
    re.IGNORECASE | re.UNICODE
)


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


def extract_year(raw_title, short_desc="", ext_desc=""):
    for candidate in (_to_text(raw_title), _to_text(short_desc), _to_text(ext_desc)):
        m = _YEAR_RE.search(candidate)
        if m:
            yr = m.group(1)
            stripped = candidate.strip()
            if stripped != yr:
                return yr
    return ""


def clean_digitalb_title(raw_title):
    orig = _to_text(raw_title).strip()
    if not orig:
        return u""
    t = re.sub(r"\s+", " ", orig).strip()
    t = _PREFIX_CAT_RE.sub("", t).strip()
    # Iteratively strip bracket tags like [HD], (2023), [16+], (Premiere), (VM), (-10)
    for _ in range(5):
        prev = t
        t = _BRACKET_NOISE_RE.sub(" ", t)
        t = _ANY_AGE_RE.sub(" ", t)
        t = _SEASON_EP_RE.sub(" ", t)
        t = _WORD_NOISE_RE.sub(" ", t)
        t = _TRAILING_SEP_RE.sub("", t)
        t = _LEADING_SEP_RE.sub("", t)
        t = re.sub(r"\s+", " ", t).strip()
        if t == prev:
            break
    # Strip trailing year only if there is still meaningful title before it
    m_yr = _YEAR_TRAILING_RE.search(t)
    if m_yr:
        head = _TRAILING_SEP_RE.sub("", t[:m_yr.start()]).strip()
        if len(head) >= 2:
            t = head
    # Clean leftover empty brackets or trailing punctuation
    t = re.sub(r"[\[\(]\s*[\]\)]", " ", t)
    t = _TRAILING_SEP_RE.sub("", _LEADING_SEP_RE.sub("", t))
    t = re.sub(r"\s+", " ", t).strip()
    return t if len(t) >= 2 else orig


clean_broadcast_title = clean_digitalb_title


def extract_original_title_from_desc(short_desc="", ext_desc=""):
    # Extract original / English title embedded in Total TV, MAXtv Sat, Pink, Antik Sat, Freesat RO, DigitAlb, or Parabole Réunion descriptions
    for block in (_to_text(short_desc), _to_text(ext_desc)):
        if not block:
            continue
        m = _ORIG_TITLE_MARKER_RE.search(block)
        if not m:
            continue
        raw_cand = m.group(1).strip()
        # Cut off if followed by metadata sentences like ". Režija:" / ". Director:" / ". Uloge:"
        raw_cand = re.split(
            r"\.\s+(?:re[zž]ija|redatelj|uloge|acteurs|actori|regia|r[eé]alisateur|director|cast|"
            r"[zž]anr|genre|godina|viti|anul|rok|sadr[zž]aj|obsah|descriere|synopsis)\b",
            raw_cand,
            maxsplit=1,
            flags=re.IGNORECASE | re.UNICODE
        )[0]
        raw_cand = raw_cand.strip().strip(u'"\x27\u201c\u201d\u201e\xab\xbb').strip()
        # Strip trailing "(SAD, 2008)" / ", SUA, 1994." / "(2011)."
        for _ in range(3):
            nxt = _ORIG_COUNTRY_YEAR_TAIL_RE.sub("", raw_cand).strip()
            if nxt == raw_cand:
                break
            raw_cand = nxt
        raw_cand = re.sub(r"[\)\]]\.?$", "", raw_cand) if ("(" not in raw_cand and "[" not in raw_cand) else raw_cand
        raw_cand = raw_cand.rstrip(".,;:/- ").strip().strip(u'"\x27\u201c\u201d\u201e\xab\xbb')
        cleaned = clean_digitalb_title(raw_cand)
        if 2 <= len(cleaned) <= 90:
            return cleaned
    return u""


def detect_eutelsat16_bouquet(channel_name="", service_ref="", title="", short_desc="", ext_desc=""):
    ch = _to_text(channel_name).lower()
    desc = u"%s %s %s" % (_to_text(title), _to_text(short_desc), _to_text(ext_desc))
    dl = desc.lower()

    if any(k in ch for k in ("digitalb", "film hits", "film aksion", "film komedi", "film drame", "film thriller", "t hd", "bang bang", "explorer", "tring")):
        return ("DigitAlb", "sq")
    if any(k in ch for k in ("pink ", "pink-", "pinkmovies", "pinkaction", "pinkfilm", "pinkpremium", "pinkcomedy")):
        return ("Pink International", "sr")
    if any(k in ch for k in ("maxtv", "cinestar premiere", "arena sport hr", "rtl ", "nova tv", "doma tv", "hrt ")):
        return ("MAXtv Sat", "hr")
    if any(k in ch for k in ("total tv", "cinestar tv", "nova s", "prva", "b92", "rts ", "star movies", "fox ", "sk ")):
        return ("Total TV", "sr")
    if any(k in ch for k in ("antik", "filmbox", "joj", "markiza", "markíza", "doma", "dajto", "ct1", "ct2", "čt", "prima", "nova cinema")):
        return ("Antik Sat", "sk")
    if any(k in ch for k in ("freesat", "pro cinema", "pro tv", "tvr ", "antena ", "kanal d ro", "film cafe", "acasă", "acasa")):
        return ("Freesat Romania", "ro")
    if any(k in ch for k in ("parabole", "reunion", "réunion", "canal+ grand", "canal+ reunion", "ocs", "tf1", "m6", "france 2", "france 3", "antenne reunion")):
        return ("Parabole Réunion", "fr")

    # Content-based fallback detection for multi-language 16°E bouquets
    if "titulli origjinal" in dl or "ritransmetim" in dl or "luajnë:" in dl or "regjia:" in dl:
        return ("DigitAlb", "sq")
    if "izvorni naziv" in dl or "izvorni naslov" in dl or "uloge:" in dl or "režija:" in dl or "španjolska" in dl:
        return ("MAXtv Sat", "hr")
    if "originalni naziv" in dl or "originalni naslov" in dl or "оригинални" in dl:
        return ("Total TV / Pink", "sr")
    if "pôvodný názov" in dl or "originálny názov" in dl or "hrajú:" in dl or "réžia:" in dl:
        return ("Antik Sat", "sk")
    if "původní název" in dl or "originální název" in dl or "hrají:" in dl or "režie:" in dl or "velká británie" in dl or "komedie" in dl:
        return ("Antik Sat", "cs")
    if "titlu original" in dl or "reluare" in dl or "regia:" in dl:
        return ("Freesat Romania", "ro")
    if "titre original" in dl or "rediffusion" in dl or "réalisé par" in dl:
        return ("Parabole Réunion", "fr")
    return ("", "")


def _safe_filename(name):
    txt = _to_text(name).strip()
    txt = re.sub(r'[\\/:*?"<>|]+', "", txt)
    txt = re.sub(r"\s+", " ", txt).strip().strip(".")
    return txt[:120] if txt else "poster"


def resolve_poster_dir(cfg=None):
    pref = ""
    if isinstance(cfg, dict):
        pref = str(cfg.get("poster_dir", "auto") or "auto").strip()
    if pref and pref.lower() != "auto":
        # Avoid creating directories on unmounted /media/hdd or /media/usb flash rootfs
        if (pref.startswith("/media/hdd/") and not os.path.isdir("/media/hdd")) or (pref.startswith("/media/usb/") and not os.path.isdir("/media/usb")):
            pref = ""
        else:
            try:
                if not os.path.exists(pref):
                    os.makedirs(pref)
                return pref
            except Exception:
                pass
    for base in ("/media/hdd", "/media/usb"):
        if os.path.isdir(base) and os.access(base, os.W_OK):
            pdir = os.path.join(base, "poster")
            try:
                if not os.path.exists(pdir):
                    os.makedirs(pdir)
                return pdir
            except Exception:
                pass
    tmp_dir = "/tmp/poster"
    try:
        if not os.path.exists(tmp_dir):
            os.makedirs(tmp_dir)
    except Exception:
        pass
    return tmp_dir


def resolve_export_dir(cfg=None):
    pref = "/tmp/poster"
    if isinstance(cfg, dict):
        pref = str(cfg.get("poster_export_path", "/tmp/poster") or "/tmp/poster").strip()
    low = pref.lower()
    if low in ("none", "off", "disabled", "false", "0"):
        return ""
    if low in ("same", "auto", ""):
        return resolve_poster_dir(cfg)
    if (pref.startswith("/media/hdd") and not os.path.isdir("/media/hdd")) or (pref.startswith("/media/usb") and not os.path.isdir("/media/usb")):
        pref = "/tmp/poster"
    try:
        if not os.path.exists(pref):
            os.makedirs(pref)
        return pref
    except Exception:
        fallback = "/tmp/poster"
        try:
            if not os.path.exists(fallback):
                os.makedirs(fallback)
        except Exception:
            pass
        return fallback


def _poster_alias_filenames(event_id=0, english_title="", clean_title="", raw_title=""):
    names = []
    seen = set()
    try:
        eid = int(event_id or 0)
    except Exception:
        eid = 0
    if eid > 0:
        eid_fn = "%d.jpg" % eid
        names.append(eid_fn)
        seen.add(eid_fn.lower())
    for cand in (raw_title, clean_title, english_title):
        t = _to_text(cand).strip()
        if not t:
            continue
        safe = _safe_filename(t)
        if not safe or safe == "poster":
            continue
        fn = safe + ".jpg"
        low = fn.lower()
        if low not in seen:
            seen.add(low)
            names.append(fn)
    return names


def _atomic_write_bytes(dest_path, data):
    tmp_path = "%s.%s.tmp" % (dest_path, threading.current_thread().ident or 0)
    with open(tmp_path, "wb") as f:
        f.write(data)
    try:
        os.replace(tmp_path, dest_path)
    except Exception:
        if os.path.exists(dest_path):
            os.remove(dest_path)
        os.rename(tmp_path, dest_path)


def export_poster_to_skin_cache(src_poster_file, event_id=0, english_title="", clean_title="", raw_title="", cfg=None):
    if not src_poster_file or not os.path.exists(src_poster_file):
        return []
    if isinstance(cfg, dict) and str(cfg.get("poster_display_mode", "osd") or "osd").strip().lower() == "disabled":
        return []
    try:
        src_size = os.path.getsize(src_poster_file)
        if src_size < 512:
            return []
    except Exception:
        return []

    export_dir = resolve_export_dir(cfg)
    if not export_dir:
        return []

    aliases = _poster_alias_filenames(
        event_id=event_id,
        english_title=english_title,
        clean_title=clean_title,
        raw_title=raw_title
    )
    if not aliases:
        return []

    exported = []
    src_data = None
    src_abs = os.path.abspath(src_poster_file)
    for fn in aliases:
        dest_path = os.path.join(export_dir, fn)
        if os.path.abspath(dest_path) == src_abs:
            exported.append(dest_path)
            continue
        try:
            if os.path.exists(dest_path) and os.path.getsize(dest_path) == src_size:
                exported.append(dest_path)
                continue
            if src_data is None:
                with open(src_poster_file, "rb") as rf:
                    src_data = rf.read()
                if not src_data or len(src_data) < 512:
                    break
            _atomic_write_bytes(dest_path, src_data)
            exported.append(dest_path)
        except Exception:
            continue
    return exported


def _ssl_context():
    try:
        return ssl.create_default_context()
    except Exception:
        return None


def _http_get_json(url, timeout=8):
    req = urllib_request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 EpgTranslatorAIMizouh1984/1.1.9",
        "Accept": "application/json",
    })
    ctx = _ssl_context()
    resp = urllib_request.urlopen(req, timeout=timeout, context=ctx) if ctx is not None else urllib_request.urlopen(req, timeout=timeout)
    return json.loads(resp.read().decode("utf-8"))


def _normalize_image_bytes(data):
    if not data or len(data) < 512:
        return None, ""
    is_jpg = (data[:3] == b"\xff\xd8\xff")
    is_png = (data[:8] == b"\x89PNG\r\n\x1a\n")
    is_webp = (len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP")
    if is_jpg:
        return data, ".jpg"
    if _PILImage is not None and (is_png or is_webp or data[:4] == b"GIF8"):
        try:
            im = _PILImage.open(io.BytesIO(data))
            if im.mode not in ("RGB", "L"):
                im = im.convert("RGB")
            elif im.mode == "L":
                im = im.convert("RGB")
            out_buf = io.BytesIO()
            im.save(out_buf, format="JPEG", quality=90)
            jpg_bytes = out_buf.getvalue()
            if jpg_bytes and jpg_bytes[:3] == b"\xff\xd8\xff":
                return jpg_bytes, ".jpg"
        except Exception:
            pass
    if is_png:
        return data, ".png"
    return None, ""


def download_poster(poster_url, english_title, clean_title, cfg=None, raw_title="", event_id=0):
    if not poster_url:
        return ""
    if isinstance(cfg, dict) and str(cfg.get("poster_display_mode", "osd") or "osd").strip().lower() == "disabled":
        return ""
    lower_u = str(poster_url).lower()
    if lower_u.endswith(".svg") or ".svg?" in lower_u:
        return ""
    pdir = resolve_poster_dir(cfg)
    fname_base = _safe_filename(english_title or clean_title or raw_title)
    dest_jpg = os.path.join(pdir, fname_base + ".jpg")
    dest_png = os.path.join(pdir, fname_base + ".png")
    try:
        existing = ""
        if os.path.exists(dest_jpg) and os.path.getsize(dest_jpg) > 1024:
            existing = dest_jpg
        elif os.path.exists(dest_png) and os.path.getsize(dest_png) > 1024:
            existing = dest_png
        if existing:
            export_poster_to_skin_cache(
                existing,
                event_id=event_id,
                english_title=english_title,
                clean_title=clean_title,
                raw_title=raw_title,
                cfg=cfg
            )
            return existing
        req = urllib_request.Request(poster_url, headers={
            "User-Agent": "Mozilla/5.0 EpgTranslatorAIMizouh1984/1.1.9",
            "Accept": "image/jpeg,image/png,image/*;q=0.8",
        })
        ctx = _ssl_context()
        resp = urllib_request.urlopen(req, timeout=12, context=ctx) if ctx is not None else urllib_request.urlopen(req, timeout=12)
        raw_data = resp.read()
        norm_data, ext = _normalize_image_bytes(raw_data)
        if not norm_data or not ext:
            return ""
        dest_path = dest_jpg if ext == ".jpg" else dest_png
        _atomic_write_bytes(dest_path, norm_data)
        export_poster_to_skin_cache(
            dest_path,
            event_id=event_id,
            english_title=english_title,
            clean_title=clean_title,
            raw_title=raw_title,
            cfg=cfg
        )
        return dest_path
    except Exception:
        return ""


def _init_tmdb_db_locked():
    global _TMDB_DB_READY
    if _TMDB_DB_READY or sqlite3 is None:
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
            """CREATE TABLE IF NOT EXISTS tmdb_cache (
                cache_key TEXT PRIMARY KEY,
                clean_title_md5 TEXT NOT NULL,
                target_lang TEXT NOT NULL,
                tmdb_id INTEGER NOT NULL DEFAULT 0,
                media_type TEXT NOT NULL DEFAULT '',
                clean_title TEXT NOT NULL,
                english_title TEXT NOT NULL,
                target_title TEXT NOT NULL,
                target_overview TEXT NOT NULL,
                english_overview TEXT NOT NULL,
                poster_path TEXT NOT NULL,
                poster_file TEXT NOT NULL,
                year TEXT NOT NULL DEFAULT '',
                rating TEXT NOT NULL DEFAULT '',
                source TEXT NOT NULL DEFAULT 'TMDB',
                found INTEGER NOT NULL DEFAULT 1,
                updated_at INTEGER NOT NULL
            )"""
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_tmdb_md5 ON tmdb_cache(clean_title_md5, target_lang)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_tmdb_clean_title ON tmdb_cache(clean_title)")
        try:
            ver_row = conn.execute("PRAGMA user_version").fetchone()
            db_ver = int(ver_row[0] or 0) if ver_row else 0
            if db_ver < 116:
                conn.execute("DELETE FROM tmdb_cache")
                conn.execute("PRAGMA user_version = 116")
        except Exception:
            pass
        conn.commit()
        _TMDB_DB_READY = True
    finally:
        conn.close()


def _tmdb_cache_key(clean_title, target_lang):
    norm = _to_text(clean_title).strip().lower()
    return _md5_hex(u"%s|%s" % (norm, target_lang)), _md5_hex(norm)


def _get_cached_tmdb(clean_title, target_lang, cfg=None, raw_title="", event_id=0):
    key_id, _title_md5 = _tmdb_cache_key(clean_title, target_lang)
    now_ts = int(time.time())
    if sqlite3 is None:
        rec = _MEM_TMDB_CACHE.get(key_id)
        if rec and not rec.get("found"):
            return {"found": False} if (now_ts - rec.get("updated_at", 0) < 45) else None
        if rec and rec.get("poster_file") and os.path.exists(rec["poster_file"]):
            export_poster_to_skin_cache(
                rec["poster_file"],
                event_id=event_id,
                english_title=rec.get("english_title", ""),
                clean_title=rec.get("clean_title", clean_title),
                raw_title=raw_title,
                cfg=cfg
            )
        return rec

    with _TMDB_LOCK:
        try:
            _init_tmdb_db_locked()
            conn = sqlite3.connect(CACHE_DB_FILE, timeout=10.0)
            try:
                row = conn.execute(
                    """SELECT tmdb_id, media_type, clean_title, english_title, target_title,
                              target_overview, english_overview, poster_path, poster_file,
                              year, rating, source, found, updated_at
                       FROM tmdb_cache WHERE cache_key = ? LIMIT 1""",
                    (key_id,)
                ).fetchone()
                if row is None:
                    return None
                (tmdb_id, media_type, c_title, eng_title, trg_title, trg_ov, eng_ov,
                 poster_path, poster_file, yr, rating, src, found, updated_at) = row
                if not found:
                    if now_ts - int(updated_at or 0) < 45:
                        return {"found": False}
                    return None
                # Re-download poster silently if file is missing on /tmp after reboot
                if poster_path and (not poster_file or not os.path.exists(poster_file)):
                    p_url = poster_path if poster_path.startswith("http") else ("https://image.tmdb.org/t/p/w500" + poster_path)
                    re_dl = download_poster(p_url, eng_title, c_title, cfg, raw_title=raw_title, event_id=event_id)
                    if re_dl:
                        poster_file = re_dl
                        conn.execute("UPDATE tmdb_cache SET poster_file = ?, updated_at = ? WHERE cache_key = ?", (poster_file, now_ts, key_id))
                        conn.commit()
                elif poster_file and os.path.exists(poster_file):
                    export_poster_to_skin_cache(
                        poster_file,
                        event_id=event_id,
                        english_title=eng_title,
                        clean_title=c_title or clean_title,
                        raw_title=raw_title,
                        cfg=cfg
                    )
                return {
                    "found": True,
                    "tmdb_id": tmdb_id,
                    "media_type": media_type,
                    "clean_title": c_title,
                    "english_title": eng_title,
                    "target_title": trg_title,
                    "target_overview": trg_ov,
                    "english_overview": eng_ov,
                    "poster_path": poster_path,
                    "poster_file": poster_file,
                    "year": yr,
                    "rating": rating,
                    "source": src or "TMDB",
                    "cached": True,
                }
            finally:
                conn.close()
        except Exception:
            return _MEM_TMDB_CACHE.get(key_id)


def _save_cached_tmdb(clean_title, target_lang, rec):
    key_id, title_md5 = _tmdb_cache_key(clean_title, target_lang)
    now_ts = int(time.time())
    if sqlite3 is None:
        rec_copy = dict(rec)
        rec_copy["updated_at"] = now_ts
        _MEM_TMDB_CACHE[key_id] = rec_copy
        return
    with _TMDB_LOCK:
        try:
            _init_tmdb_db_locked()
            conn = sqlite3.connect(CACHE_DB_FILE, timeout=10.0)
            try:
                conn.execute(
                    """INSERT OR REPLACE INTO tmdb_cache
                    (cache_key, clean_title_md5, target_lang, tmdb_id, media_type, clean_title,
                     english_title, target_title, target_overview, english_overview,
                     poster_path, poster_file, year, rating, source, found, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        key_id,
                        title_md5,
                        target_lang,
                        int(rec.get("tmdb_id", 0) or 0),
                        _to_text(rec.get("media_type", "")),
                        _to_text(clean_title),
                        _to_text(rec.get("english_title", "")),
                        _to_text(rec.get("target_title", "")),
                        _to_text(rec.get("target_overview", "")),
                        _to_text(rec.get("english_overview", "")),
                        _to_text(rec.get("poster_path", "")),
                        _to_text(rec.get("poster_file", "")),
                        _to_text(rec.get("year", "")),
                        _to_text(rec.get("rating", "")),
                        _to_text(rec.get("source", "TMDB")),
                        1 if rec.get("found", True) else 0,
                        now_ts,
                    )
                )
                conn.commit()
            finally:
                conn.close()
        except Exception:
            pass


def _tmdb_lang_code(lang_code):
    c = (lang_code or "ar").strip()
    if c == "zh-CN":
        return "zh-CN"
    if c == "zh-TW":
        return "zh-TW"
    return c.split("-")[0] if "-" in c else c


def _pick_tmdb_candidate(results, target_year=""):
    candidates = [r for r in (results or []) if r.get("media_type") in ("movie", "tv")]
    if not candidates:
        return None
    def score(item):
        s = float(item.get("popularity", 0.0) or 0.0)
        if item.get("poster_path"):
            s += 40.0
        dt = item.get("release_date") or item.get("first_air_date") or ""
        if target_year and dt.startswith(str(target_year)):
            s += 120.0
        if item.get("vote_count", 0) > 20:
            s += 15.0
        return s
    candidates.sort(key=score, reverse=True)
    return candidates[0]


def _query_tmdb_official(tmdb_key, query_titles, target_lang, lang_hints=None, year_hint="", cfg=None):
    if isinstance(query_titles, (str,)) or not isinstance(query_titles, (list, tuple)):
        query_titles = [query_titles]
    hints = []
    for h in (lang_hints or [None, "en-US", "sq", "sr", "hr", "sk", "ro", "fr"]):
        if h not in hints:
            hints.append(h)

    best = None
    matched_query = query_titles[0] if query_titles else ""
    for qt in query_titles:
        qt_str = _to_text(qt).strip()
        if len(qt_str) < 2:
            continue
        q = urllib_parse.quote(_to_utf8_bytes(qt_str))
        for lh in hints:
            lang_param = ("&language=%s" % lh) if lh else ""
            s_url = "https://api.themoviedb.org/3/search/multi?api_key=%s&query=%s%s&include_adult=false" % (
                tmdb_key, q, lang_param
            )
            try:
                data = _http_get_json(s_url, timeout=7)
                best = _pick_tmdb_candidate(data.get("results", []), year_hint)
                if best:
                    matched_query = qt_str
                    break
            except Exception:
                continue
        if best:
            break

    if not best:
        return None

    tmdb_id = int(best.get("id", 0) or 0)
    media_type = best.get("media_type", "movie")
    if not tmdb_id:
        return None

    en_url = "https://api.themoviedb.org/3/%s/%d?api_key=%s&language=en-US" % (media_type, tmdb_id, tmdb_key)
    tr_code = _tmdb_lang_code(target_lang)
    tr_url = "https://api.themoviedb.org/3/%s/%d?api_key=%s&language=%s" % (media_type, tmdb_id, tmdb_key, tr_code)

    en_data = {}
    tr_data = {}
    try:
        en_data = _http_get_json(en_url, timeout=7)
    except Exception:
        en_data = best
    if tr_code != "en":
        try:
            tr_data = _http_get_json(tr_url, timeout=7)
        except Exception:
            tr_data = {}

    english_title = _to_text(
        en_data.get("title") or en_data.get("name") or best.get("title") or best.get("name") or matched_query
    ).strip()
    target_title = _to_text(
        tr_data.get("title") or tr_data.get("name") or ""
    ).strip()
    english_overview = _to_text(en_data.get("overview") or best.get("overview") or "").strip()
    target_overview = _to_text(tr_data.get("overview") or "").strip()
    poster_path = _to_text(
        en_data.get("poster_path") or tr_data.get("poster_path") or best.get("poster_path") or ""
    ).strip()
    rel_date = _to_text(
        en_data.get("release_date") or en_data.get("first_air_date") or best.get("release_date") or best.get("first_air_date") or ""
    )
    year_str = rel_date[:4] if len(rel_date) >= 4 else year_hint
    vote_avg = en_data.get("vote_average") or best.get("vote_average") or 0
    rating_str = ("%.1f" % float(vote_avg)) if vote_avg else ""

    poster_file = ""
    if poster_path:
        poster_url = "https://image.tmdb.org/t/p/w500" + poster_path
        poster_file = download_poster(poster_url, english_title, matched_query, cfg)

    return {
        "found": True,
        "tmdb_id": tmdb_id,
        "media_type": media_type,
        "clean_title": matched_query,
        "english_title": english_title,
        "target_title": target_title,
        "target_overview": target_overview,
        "english_overview": english_overview,
        "poster_path": poster_path,
        "poster_file": poster_file,
        "year": year_str,
        "rating": rating_str,
        "source": "TMDB",
        "cached": False,
    }


def _extract_c5_hint_text(data):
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
            elif isinstance(item, (str,)) or (hasattr(item, "strip") and not isinstance(item, bytes)):
                s = _to_text(item).strip()
                if s and len(data) == 1:
                    parts.append(s)
        return u"".join(parts).strip()
    return ""


def _strip_movie_hint_prefix(txt):
    s = _to_text(txt).strip()
    s = re.sub(r"^(?:movie|film|title|cinema)\s*[:\-]\s*", "", s, flags=re.IGNORECASE).strip()
    return s.strip("'«»„“ ")


def _translate_title_to_en_candidates(raw_title, src_lang=""):
    t_str = _to_text(raw_title).strip()
    if len(t_str) < 2:
        return []
    sl_hint = (src_lang or "").split("-")[0].strip().lower()
    if sl_hint in ("", "auto") or len(sl_hint) > 5:
        sl_hint = ""

    cands = []
    seen = set()

    def _add_cand(val):
        cleaned = _strip_movie_hint_prefix(val)
        low = cleaned.lower()
        if (
            cleaned
            and low != t_str.lower()
            and 2 <= len(cleaned) <= 100
            and "mymemory" not in low
            and "invalid language" not in low
            and low not in seen
        ):
            seen.add(low)
            cands.append(cleaned)

    prompts = [u"Film: %s" % t_str, t_str]
    try:
        from .ai_providers import _call_google_multiq_batch, _call_bing_batch, _translate_single_free
        gq = _call_google_multiq_batch(prompts, "en", src_lang=sl_hint)
        if gq:
            for item in gq:
                _add_cand(item)
        bg = _call_bing_batch(prompts, "en", src_lang=sl_hint)
        if bg:
            for item in bg:
                _add_cand(item)
        if not cands:
            out = _translate_single_free(t_str, "en", src_lang=sl_hint)
            _add_cand(out)
    except Exception:
        pass

    if cands:
        return cands[:4]

    sl_attempts = [sl_hint, "auto"] if (sl_hint and sl_hint != "en") else ["auto"]
    q = urllib_parse.quote(_to_utf8_bytes(t_str))
    for sl_try in sl_attempts:
        try:
            c5_url = "https://clients5.google.com/translate_a/t?client=dict-chrome-ex&sl=%s&tl=en&q=%s" % (sl_try, q)
            data = _http_get_json(c5_url, timeout=4.5)
            _add_cand(_extract_c5_hint_text(data))
            if cands:
                return cands[:4]
        except Exception:
            pass
    mm_pairs = (["%s|en" % sl_hint, "autodetect|en"] if (sl_hint and sl_hint != "en") else ["autodetect|en"])
    for pair in mm_pairs:
        try:
            mm_url = "https://api.mymemory.translated.net/get?q=%s&langpair=%s" % (q, urllib_parse.quote(pair))
            mm_data = _http_get_json(mm_url, timeout=4.5)
            _add_cand((mm_data.get("responseData") or {}).get("translatedText", ""))
            if cands:
                return cands[:4]
        except Exception:
            pass
    return cands[:4]


def _translate_title_to_en_hint(raw_title, src_lang=""):
    cands = _translate_title_to_en_candidates(raw_title, src_lang=src_lang)
    return cands[0] if cands else ""


def _extract_cast_hints(short_desc="", ext_desc=""):
    hints = []
    seen = set()
    _STOP_NAMES = set([
        "pas", "dhe", "nga", "prej", "shba", "britania", "francuska", "spanjolska",
        "film", "aksion", "drame", "komedi", "triler", "digitalb", "total", "pink",
        "maxtv", "new", "york", "los", "angeles", "shangri", "la", "pantera", "europa",
        "europ", "bot", "filmi", "tret", "ciklit", "me", "pasi", "gjate"
    ])
    text = u"%s, %s" % (_to_text(short_desc), _to_text(ext_desc))
    for m in re.finditer(r"\b([A-Z][a-zA-Z'’-]{1,18}(?:\s+[A-Z][a-zA-Z'’-]{1,18}){1,2})\b", text):
        cand = m.group(1).strip()
        words = [w.strip(".,;:'’") for w in cand.split()]
        if len(words) >= 2 and not any(w.lower() in _STOP_NAMES for w in words):
            low = cand.lower()
            if low not in seen:
                seen.add(low)
                hints.append(cand)
                if len(hints) >= 5:
                    break
    return hints


def _ascii_fold(txt):
    s = _to_text(txt)
    try:
        nfkd = unicodedata.normalize("NFKD", s)
        return u"".join([c for c in nfkd if not unicodedata.combining(c)]).replace(u"đ", u"d").replace(u"Đ", u"D").replace(u"ł", u"l").replace(u"Ł", u"L")
    except Exception:
        return s


_WIKI_MEDIA_KW = (
    "film", "movie", "филм", "фильм", "телесериал", "серија", "serija", "seria", "series",
    "televisi", "sitcom", "drama", "thriller", "comedy", "komedija", "documentary",
    "dokumentar", "miniseries", "miniserija", "championship", "league", "telenovela",
    "soap opera", "animated", "anime", "tv show", "tv program"
)

_WIKI_REJECT_KW = (
    "television station", "television channel", "tv channel", "tv network", "broadcaster",
    "televizijska stanica", "televizija", "tv stanica", "kanal", "radio station",
    "island", "lake", "river", "park", "mountain", "municipality", "district", "neighborhood",
    "capital", "city", "town", "village", "actress", "actor", "glumac", "glumica",
    "singer", "politician", "footballer", "writer", "author", "composer", "painter",
    "album", "song", "single", "company", "software", "brand", "jezero", "ostrvo", "reka",
    "grad", "sportsko društvo", "sports club", "stadium"
)


def _is_valid_wiki_media_page(page, query_title, year_hint=""):
    p_title = _to_text(page.get("title") or "").strip()
    desc_l = _to_text(page.get("description") or "").lower()
    p_title_l = p_title.lower()

    has_media = any(k in desc_l or k in p_title_l for k in _WIKI_MEDIA_KW)
    is_rejected = any(k in desc_l or k in p_title_l for k in _WIKI_REJECT_KW)
    if is_rejected and not has_media:
        return False, 0

    thumb_info = page.get("thumbnail") or {}
    tw = int(thumb_info.get("width", 0) or 0)
    th = int(thumb_info.get("height", 0) or 0)
    if tw > 0 and th > 0 and tw > th * 1.18:
        return False, 0

    q_words = set([w for w in re.split(r"\W+", _ascii_fold(query_title).lower()) if len(w) >= 3])
    t_words = set([w for w in re.split(r"\W+", _ascii_fold(p_title).lower()) if len(w) >= 3])
    overlap = len(q_words & t_words)

    if not has_media and overlap == 0 and not (year_hint and year_hint in desc_l):
        return False, 0

    score = 0
    if has_media:
        score += 50
    if year_hint and year_hint in desc_l:
        score += 45
    score += overlap * 15
    if thumb_info.get("source"):
        score += 10
    if page.get("langlinks"):
        score += 10
    return score >= 25, score


def _fetch_wiki_target_title(en_title, target_lang="ar"):
    if not en_title or not target_lang:
        return ""
    tl = _tmdb_lang_code(target_lang).split("-")[0].lower()
    if tl == "en":
        return ""
    try:
        q = urllib_parse.quote(_to_utf8_bytes(en_title.strip()))
        api = (
            "https://en.wikipedia.org/w/api.php?action=query&titles=%s"
            "&redirects=1&prop=langlinks&lllang=%s&format=json"
        ) % (q, urllib_parse.quote(tl))
        data = _http_get_json(api, timeout=3.5)
        pages = (data.get("query") or {}).get("pages") or {}
        if isinstance(pages, dict):
            for p in pages.values():
                lls = p.get("langlinks") or []
                if lls and isinstance(lls, list):
                    tr = _to_text(lls[0].get("*") or lls[0].get("title") or "").strip()
                    tr = re.sub(r"\s*\([^)]*\)\s*$", "", tr).strip()
                    if tr:
                        return tr
    except Exception:
        pass
    return ""


def _query_wikipedia_poster_and_en_title(query_titles, bouquet_lang="", year_hint="", cfg=None):
    wiki_langs = []
    b_short = bouquet_lang.split("-")[0] if bouquet_lang else ""
    if b_short and b_short != "en":
        wiki_langs.append(b_short)
    if b_short in ("sr", "hr", "bs") and "sh" not in wiki_langs:
        wiki_langs.append("sh")
    for wl in ("en", "sr", "hr", "sh", "sq", "sk", "cs", "ro", "fr"):
        if wl not in wiki_langs:
            wiki_langs.append(wl)
    wiki_langs = wiki_langs[:5]

    for qt in query_titles[:2]:
        qt_str = _to_text(qt).strip()
        if len(qt_str) < 2:
            continue
        search_terms = [u"%s %s" % (qt_str, year_hint)] if year_hint else []
        search_terms.append(qt_str)
        for st in search_terms:
            q = urllib_parse.quote(_to_utf8_bytes(st))
            for wl in wiki_langs:
                api = (
                    "https://%s.wikipedia.org/w/api.php?action=query&generator=search"
                    "&gsrsearch=%s&gsrlimit=4&prop=pageimages|langlinks|description"
                    "&piprop=thumbnail&pithumbsize=500&lllang=en&format=json"
                ) % (wl, q)
                try:
                    data = _http_get_json(api, timeout=4.5)
                    pages = (data.get("query") or {}).get("pages") or {}
                    if not isinstance(pages, dict) or not pages:
                        continue
                    sorted_pages = sorted(pages.values(), key=lambda p: p.get("index", 99))
                    best_p = None
                    best_sc = -1
                    for p in sorted_pages:
                        ok, sc = _is_valid_wiki_media_page(p, qt_str, year_hint=year_hint)
                        if ok and sc > best_sc:
                            best_p = p
                            best_sc = sc
                    if best_p is None:
                        continue

                    en_title = ""
                    lls = best_p.get("langlinks") or []
                    if lls and isinstance(lls, list):
                        en_title = _to_text(lls[0].get("*") or lls[0].get("title") or "").strip()
                    elif wl == "en":
                        en_title = _to_text(best_p.get("title") or "").strip()
                    if en_title:
                        en_title = re.sub(r"\s*\([^)]*(?:film|series|TV|album|miniseries)[^)]*\)\s*$", "", en_title, flags=re.IGNORECASE).strip()

                    thumb = ((best_p.get("thumbnail") or {}).get("source") or "").strip()
                    desc = _to_text(best_p.get("description") or "").strip()
                    if en_title or thumb:
                        return en_title, thumb, desc
                except Exception:
                    continue
    return "", "", ""


def _search_imdb_suggestion(clean_title, year_hint="", cast_hints=None, cfg=None):
    variants = [clean_title]
    folded = _ascii_fold(clean_title).strip()
    if folded and folded.lower() != clean_title.lower():
        variants.append(folded)

    allowed_q = ("feature", "tv series", "tv mini-series", "tv movie", "documentary", "tv special", "short", "video")
    y_hint_int = int(year_hint) if (year_hint and str(year_hint).isdigit()) else 0
    cast_surnames = []
    for ch in (cast_hints or []):
        parts = [p.strip(".,'’").lower() for p in ch.split() if len(p) >= 3]
        if parts:
            cast_surnames.append(parts[-1])

    for cand_title in variants:
        first_c = ""
        for ch in _ascii_fold(cand_title).lower():
            if ch.isalnum():
                first_c = ch
                break
        if not first_c:
            continue
        q = urllib_parse.quote(_to_utf8_bytes(cand_title.lower()))
        url = "https://v3.sg.media-imdb.com/suggestion/%s/%s.json" % (first_c, q)
        try:
            data = _http_get_json(url, timeout=4.5)
            items = data.get("d") or []
            if not isinstance(items, list) or not items:
                continue
            scored = []
            first_media_seen = False
            q_words = set([w for w in re.split(r"\W+", folded.lower()) if len(w) >= 3])
            for pos, item in enumerate(items):
                if not isinstance(item, dict):
                    continue
                q_type = _to_text(item.get("q") or "").strip().lower()
                if q_type not in allowed_q:
                    continue
                is_first_media = not first_media_seen
                first_media_seen = True
                l_title = _to_text(item.get("l") or "").strip()
                l_folded = _ascii_fold(l_title).lower()
                l_words = set([w for w in re.split(r"\W+", l_folded) if len(w) >= 3])
                overlap_cnt = len(q_words & l_words)
                has_word_match = overlap_cnt > 0
                is_exact_title = (l_folded == folded.lower())
                stars = _to_text(item.get("s") or "").strip()
                stars_l = _ascii_fold(stars).lower()
                cast_match = any(sn in stars_l for sn in cast_surnames)
                yr = str(item.get("y") or "")
                yr_int = int(yr) if yr.isdigit() else 0

                # Strict release-year mismatch guard so wrong decade/adjacent-year false positives do not hijack lookup
                if y_hint_int and yr_int:
                    ydiff = abs(yr_int - y_hint_int)
                    if ydiff > 5:
                        continue
                    if ydiff > 3 and not is_exact_title and not cast_match:
                        continue
                    if is_first_media and not has_word_match and not cast_match and ydiff >= 1:
                        continue
                    if q_type in ("short", "video") and ydiff > 1:
                        continue

                # Avoid unrelated autocomplete hijacks when title matches zero words and zero cast
                if q_words and overlap_cnt == 0 and not cast_match and not is_exact_title:
                    continue
                if q_type in ("video", "short") and not is_exact_title and not cast_match:
                    continue
                if len(q_words) >= 3 and overlap_cnt < 2 and not is_exact_title and not cast_match:
                    continue
                if not is_first_media and not has_word_match and not cast_match and not (y_hint_int and yr_int and yr_int == y_hint_int):
                    continue

                img = item.get("i") or {}
                img_url = _to_text(img.get("imageUrl") if isinstance(img, dict) else "").strip()
                if not img_url:
                    continue
                iw = int(img.get("width", 0) or 0) if isinstance(img, dict) else 0
                ih = int(img.get("height", 0) or 0) if isinstance(img, dict) else 0
                if iw > 0 and ih > 0 and ih < iw * 0.68:
                    continue

                sc = 100.0 - (pos * 12.0)
                if cast_match:
                    sc += 95.0
                if y_hint_int and yr_int:
                    yd = abs(yr_int - y_hint_int)
                    if yd == 0:
                        sc += 110.0
                    elif yd == 1:
                        sc += 80.0
                    elif yd == 2:
                        sc += 35.0
                if q_type in ("feature", "tv series", "tv mini-series"):
                    sc += 25.0
                elif q_type in ("short", "video"):
                    sc -= 20.0
                if is_exact_title:
                    sc += 65.0
                elif has_word_match:
                    sc += overlap_cnt * 18.0
                scored.append((sc, item, img_url))
            if not scored:
                continue
            scored.sort(key=lambda x: x[0], reverse=True)
            best_item, best_img = scored[0][1], scored[0][2]
            eng_title = _to_text(best_item.get("l") or clean_title).strip()
            yr = str(best_item.get("y") or year_hint or "")
            q_type = _to_text(best_item.get("q") or "feature").lower()
            m_type = "tv" if "tv" in q_type else "movie"
            sized_img = re.sub(r"\._V1_.*\.jpg$", "._V1_UX500_.jpg", best_img)
            poster_file = download_poster(sized_img, eng_title, clean_title, cfg)
            if not poster_file and sized_img != best_img:
                poster_file = download_poster(best_img, eng_title, clean_title, cfg)
            if poster_file:
                return {
                    "found": True,
                    "tmdb_id": 0,
                    "media_type": m_type,
                    "clean_title": clean_title,
                    "english_title": eng_title,
                    "target_title": "",
                    "target_overview": "",
                    "english_overview": _to_text(best_item.get("s") or "").strip(),
                    "poster_path": sized_img,
                    "poster_file": poster_file,
                    "year": yr,
                    "rating": "",
                    "source": "IMDb/Poster",
                    "cached": False,
                }
        except Exception:
            continue
    return None


def _search_itunes_and_tvmaze(query_titles, year_hint="", cast_hints=None, cfg=None):
    for qt in query_titles:
        clean_title = _to_text(qt).strip()
        if len(clean_title) < 2:
            continue
        # 1) IMDb Suggestion API
        imdb_res = _search_imdb_suggestion(clean_title, year_hint=year_hint, cast_hints=cast_hints, cfg=cfg)
        if imdb_res is not None:
            return imdb_res

        q = urllib_parse.quote(_to_utf8_bytes(clean_title))
        # 2) iTunes Movies
        try:
            it_url = "https://itunes.apple.com/search?term=%s&media=movie&entity=movie&limit=6" % q
            data = _http_get_json(it_url, timeout=5)
            results = data.get("results", []) or []
            best = None
            for item in results:
                rel_yr = _to_text(item.get("releaseDate", ""))[:4]
                if year_hint and rel_yr == str(year_hint):
                    best = item
                    break
            if best is None and results:
                cand = results[0]
                rel_yr = _to_text(cand.get("releaseDate", ""))[:4]
                if not (year_hint and year_hint.isdigit() and rel_yr.isdigit() and abs(int(rel_yr) - int(year_hint)) > 3):
                    best = cand
            if best and best.get("trackName"):
                eng_title = _to_text(best.get("trackName", clean_title)).strip()
                art = _to_text(best.get("artworkUrl100", "")).replace("100x100bb", "500x750bb")
                yr = _to_text(best.get("releaseDate", ""))[:4] or year_hint
                poster_file = download_poster(art, eng_title, clean_title, cfg) if art else ""
                if poster_file:
                    return {
                        "found": True,
                        "tmdb_id": 0,
                        "media_type": "movie",
                        "clean_title": clean_title,
                        "english_title": eng_title,
                        "target_title": "",
                        "target_overview": "",
                        "english_overview": _to_text(best.get("longDescription") or best.get("shortDescription") or "").strip(),
                        "poster_path": art,
                        "poster_file": poster_file,
                        "year": yr,
                        "rating": "",
                        "source": "Catalog/Poster",
                        "cached": False,
                    }
        except Exception:
            pass

        # 3) TVMaze Multi-Search (year & genre-aware so game shows don't hijack single-word film queries)
        try:
            tv_url = "https://api.tvmaze.com/search/shows?q=%s" % q
            tv_list = _http_get_json(tv_url, timeout=5)
            show = None
            qt_fold = _ascii_fold(clean_title).lower()
            qt_words = [w for w in re.split(r"\W+", qt_fold) if len(w) >= 3]
            if isinstance(tv_list, list) and tv_list:
                for entry in tv_list[:5]:
                    s_obj = entry.get("show") if isinstance(entry, dict) else None
                    if not isinstance(s_obj, dict):
                        continue
                    s_name = _ascii_fold(_to_text(s_obj.get("name") or "")).lower().strip()
                    s_words = [w for w in re.split(r"\W+", s_name) if len(w) >= 3]
                    s_type = _to_text(s_obj.get("type") or "").lower()
                    is_exact_tv = (s_name == qt_fold)
                    if s_type in ("game show", "reality", "talk show", "variety", "news") and not is_exact_tv:
                        continue
                    if len(qt_words) <= 1 and not is_exact_tv and len(s_words) > 1:
                        continue
                    s_yr = _to_text(s_obj.get("premiered", ""))[:4]
                    if year_hint and s_yr == str(year_hint):
                        show = s_obj
                        break
                    if show is None and not (year_hint and year_hint.isdigit() and s_yr.isdigit() and abs(int(s_yr) - int(year_hint)) > 4):
                        show = s_obj
            if isinstance(show, dict) and show.get("name"):
                eng_title = _to_text(show.get("name", clean_title)).strip()
                img_info = show.get("image") or {}
                art = _to_text(img_info.get("original") or img_info.get("medium") or "")
                summary = re.sub(r"<[^>]+>", " ", _to_text(show.get("summary") or "")).strip()
                yr = _to_text(show.get("premiered", ""))[:4] or year_hint
                rating_val = (show.get("rating") or {}).get("average") or ""
                poster_file = download_poster(art, eng_title, clean_title, cfg) if art else ""
                if poster_file:
                    return {
                        "found": True,
                        "tmdb_id": 0,
                        "media_type": "tv",
                        "clean_title": clean_title,
                        "english_title": eng_title,
                        "target_title": "",
                        "target_overview": "",
                        "english_overview": summary,
                        "poster_path": art,
                        "poster_file": poster_file,
                        "year": yr,
                        "rating": str(rating_val) if rating_val else "",
                        "source": "TVMaze/Poster",
                        "cached": False,
                    }
        except Exception:
            pass

        # 4) iTunes TV Seasons fallback
        try:
            tvs_url = "https://itunes.apple.com/search?term=%s&media=tvShow&entity=tvSeason&limit=4" % q
            data = _http_get_json(tvs_url, timeout=4.5)
            results = data.get("results", []) or []
            if results and results[0].get("collectionName"):
                item = results[0]
                eng_title = _to_text(item.get("artistName") or item.get("collectionName") or clean_title).strip()
                art = _to_text(item.get("artworkUrl100", "")).replace("100x100bb", "500x750bb")
                yr = _to_text(item.get("releaseDate", ""))[:4] or year_hint
                poster_file = download_poster(art, eng_title, clean_title, cfg) if art else ""
                if poster_file:
                    return {
                        "found": True,
                        "tmdb_id": 0,
                        "media_type": "tv",
                        "clean_title": clean_title,
                        "english_title": eng_title,
                        "target_title": "",
                        "target_overview": "",
                        "english_overview": _to_text(item.get("longDescription") or "").strip(),
                        "poster_path": art,
                        "poster_file": poster_file,
                        "year": yr,
                        "rating": "",
                        "source": "TV/Poster",
                        "cached": False,
                    }
        except Exception:
            pass
    return None


def _query_keyless_fallback(query_titles, year_hint="", bouquet_lang="", target_lang="ar", cast_hints=None, suffix_candidates=None, cfg=None):
    if isinstance(query_titles, (str,)) or not isinstance(query_titles, (list, tuple)):
        query_titles = [query_titles]

    # Fast primary IMDb check on primary candidate + explicit suffix titles (e.g. "Pantera")
    fast_imdb_cands = list(query_titles[:1])
    for sc in (suffix_candidates or []):
        if sc not in fast_imdb_cands:
            fast_imdb_cands.append(sc)
    for fc in fast_imdb_cands:
        imdb_fast = _search_imdb_suggestion(fc, year_hint=year_hint, cast_hints=cast_hints, cfg=cfg)
        if imdb_fast is not None:
            if not imdb_fast.get("target_title") and imdb_fast.get("english_title") and target_lang != "en":
                wiki_tr = _fetch_wiki_target_title(imdb_fast["english_title"], target_lang=target_lang)
                if wiki_tr:
                    imdb_fast["target_title"] = wiki_tr
            return imdb_fast

    # Run Cross-Language Wikipedia + English Title Hints in PARALLEL for fast resolution
    wiki_box = {"en": "", "img": "", "desc": ""}
    tr_box = {"cands": []}

    def run_wiki():
        w_en, w_img, w_desc = _query_wikipedia_poster_and_en_title(
            query_titles, bouquet_lang=bouquet_lang, year_hint=year_hint, cfg=cfg
        )
        wiki_box["en"] = w_en
        wiki_box["img"] = w_img
        wiki_box["desc"] = w_desc

    def run_tr():
        if query_titles:
            tr_box["cands"] = _translate_title_to_en_candidates(query_titles[0], bouquet_lang)

    th_w = threading.Thread(target=run_wiki)
    th_t = threading.Thread(target=run_tr)
    th_w.daemon = True
    th_t.daemon = True
    th_w.start()
    th_t.start()
    th_w.join(4.5)
    th_t.join(4.5)

    extra_hints = []
    wiki_en = wiki_box["en"]
    wiki_img = wiki_box["img"]
    wiki_desc = wiki_box["desc"]
    en_cands = tr_box["cands"] or []

    if wiki_en and wiki_en not in query_titles:
        extra_hints.append(wiki_en)
    for en_tr in en_cands:
        if en_tr and en_tr not in query_titles and en_tr not in extra_hints:
            extra_hints.append(en_tr)
        if en_tr and ":" in en_tr:
            en_sub = en_tr.split(":", 1)[1].strip()
            if len(en_sub) >= 4 and en_sub not in extra_hints:
                extra_hints.append(en_sub)

    if extra_hints:
        res2 = _search_itunes_and_tvmaze(extra_hints, year_hint=year_hint, cast_hints=cast_hints, cfg=cfg)
        if res2 is not None:
            if not res2.get("target_title") and res2.get("english_title") and target_lang != "en":
                wiki_tr = _fetch_wiki_target_title(res2["english_title"], target_lang=target_lang)
                if wiki_tr:
                    res2["target_title"] = wiki_tr
            return res2

    res = _search_itunes_and_tvmaze(query_titles, year_hint=year_hint, cast_hints=cast_hints, cfg=cfg)
    if res is not None:
        if not res.get("target_title") and res.get("english_title") and target_lang != "en":
            wiki_tr = _fetch_wiki_target_title(res["english_title"], target_lang=target_lang)
            if wiki_tr:
                res["target_title"] = wiki_tr
        return res

    if wiki_img:
        best_title = wiki_en or (extra_hints[0] if extra_hints else _to_text(query_titles[0]))
        poster_file = download_poster(wiki_img, best_title, query_titles[0], cfg)
        if poster_file:
            wiki_tr = _fetch_wiki_target_title(best_title, target_lang=target_lang) if target_lang != "en" else ""
            return {
                "found": True,
                "tmdb_id": 0,
                "media_type": "event",
                "clean_title": _to_text(query_titles[0]),
                "english_title": best_title,
                "target_title": wiki_tr,
                "target_overview": "",
                "english_overview": wiki_desc,
                "poster_path": wiki_img,
                "poster_file": poster_file,
                "year": year_hint,
                "rating": "",
                "source": "Wiki/Poster",
                "cached": False,
            }
    return None


def _looks_like_swapped_short_title(raw_title, short_desc):
    r_str = _to_text(raw_title).strip()
    s_str = _to_text(short_desc).strip()
    if len(r_str) < 55 or not (2 <= len(s_str) <= 45):
        return False
    if s_str.startswith("(") or s_str.startswith("["):
        return False
    if "/" in s_str or " · " in s_str or ":" in s_str:
        return False
    return True


def fetch_tmdb_metadata_and_poster(cfg, raw_title, short_desc="", ext_desc="", channel_name="", service_ref="", ai_title="", ai_year="", event_id=0):
    d_mode = str(cfg.get("poster_display_mode", "osd") or "osd").strip().lower()
    if not raw_title or d_mode == "disabled" or not bool(cfg.get("tmdb_enabled", True)):
        return None

    use_clean = bool(cfg.get("sanitize_titles", True))
    clean_title = clean_digitalb_title(raw_title) if use_clean else _to_text(raw_title).strip()
    extracted_orig = extract_original_title_from_desc(short_desc, ext_desc)
    bouquet_name, bouquet_lang = detect_eutelsat16_bouquet(channel_name, service_ref, raw_title, short_desc, ext_desc)
    cast_hints = _extract_cast_hints(short_desc, ext_desc)

    ai_clean = clean_digitalb_title(ai_title) if ai_title else ""
    swapped_short = clean_digitalb_title(short_desc) if _looks_like_swapped_short_title(raw_title, short_desc) else ""

    query_candidates = []
    suffix_candidates = []
    if ai_clean and len(ai_clean) >= 2:
        query_candidates.append(ai_clean)
    if extracted_orig and extracted_orig not in query_candidates:
        query_candidates.append(extracted_orig)
    if swapped_short and swapped_short not in query_candidates:
        query_candidates.append(swapped_short)
    if clean_title and clean_title not in query_candidates:
        query_candidates.append(clean_title)
    if clean_title and (":" in clean_title or " - " in clean_title):
        parts_split = re.split(r"\s*[:\-]\s+", clean_title, maxsplit=1)
        prefix_part = parts_split[0].strip()
        if len(prefix_part) >= 3 and prefix_part not in query_candidates:
            query_candidates.append(prefix_part)
        if len(parts_split) > 1:
            suffix_part = parts_split[1].strip()
            if len(suffix_part) >= 5 and suffix_part not in query_candidates:
                suffix_candidates.append(suffix_part)
    if not query_candidates:
        return None

    primary_key_head = ai_clean or extracted_orig or swapped_short
    cache_key_title = u"%s|%s" % (primary_key_head, clean_title) if (primary_key_head and primary_key_head != clean_title) else clean_title
    target_lang = cfg.get("target_lang", "ar")
    use_cache = bool(cfg.get("cache_enabled", True))
    if use_cache:
        cached = _get_cached_tmdb(cache_key_title, target_lang, cfg, raw_title=raw_title, event_id=event_id)
        if cached is None and cache_key_title != clean_title:
            cached = _get_cached_tmdb(clean_title, target_lang, cfg, raw_title=raw_title, event_id=event_id)
        if cached is not None:
            if cached.get("found"):
                if extracted_orig and not cached.get("extracted_original"):
                    cached["extracted_original"] = extracted_orig
                if bouquet_name and not cached.get("bouquet"):
                    cached["bouquet"] = bouquet_name
                return cached
            if not ai_clean:
                return None

    year_hint = extract_year(raw_title, short_desc, ext_desc) or (_to_text(ai_year).strip()[:4] if ai_year else "")
    tmdb_key = str(cfg.get("api_keys", {}).get("tmdb", "") or "").strip()

    lang_hints = [None]
    if bouquet_lang:
        lang_hints.append(bouquet_lang)
    for extra_lang in ("en-US", "sq", "sr", "hr", "sk", "cs", "ro", "fr"):
        if extra_lang not in lang_hints:
            lang_hints.append(extra_lang)

    res = None
    if tmdb_key:
        res = _query_tmdb_official(tmdb_key, query_candidates + suffix_candidates, target_lang, lang_hints=lang_hints, year_hint=year_hint, cfg=cfg)
        if res is None:
            wiki_en, _wimg, _wdesc = _query_wikipedia_poster_and_en_title(query_candidates, bouquet_lang=bouquet_lang, year_hint=year_hint, cfg=cfg)
            tr_en = _translate_title_to_en_hint(swapped_short or clean_title, bouquet_lang)
            extra_tmdb = [x for x in (wiki_en, tr_en) if x and x not in query_candidates]
            if extra_tmdb:
                res = _query_tmdb_official(tmdb_key, extra_tmdb, target_lang, lang_hints=[None, "en-US"], year_hint=year_hint, cfg=cfg)
    if res is None:
        res = _query_keyless_fallback(
            query_candidates,
            year_hint=year_hint,
            bouquet_lang=bouquet_lang,
            target_lang=target_lang,
            cast_hints=cast_hints,
            suffix_candidates=suffix_candidates,
            cfg=cfg
        )

    if res is not None:
        res["extracted_original"] = extracted_orig or swapped_short
        res["bouquet"] = bouquet_name
        res["clean_title"] = swapped_short or clean_title
        if res.get("poster_file"):
            res["exported_files"] = export_poster_to_skin_cache(
                res.get("poster_file"),
                event_id=event_id,
                english_title=res.get("english_title", ""),
                clean_title=res.get("clean_title", ""),
                raw_title=raw_title,
                cfg=cfg
            )
        if use_cache:
            _save_cached_tmdb(cache_key_title, target_lang, res)
            if cache_key_title != clean_title:
                _save_cached_tmdb(clean_title, target_lang, res)
        return res

    if use_cache and not ai_clean:
        _save_cached_tmdb(cache_key_title, target_lang, {"found": False})
    return None
