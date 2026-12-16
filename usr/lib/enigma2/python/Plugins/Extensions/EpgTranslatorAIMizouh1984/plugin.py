# -*- coding: utf-8 -*-
# Epg translator ai mizouh1984 - Main Enigma2 Plugin
# Supports OpenATV, OpenPLi, OpenBH, Egami, VTi, DreamOS (Python 2 & Python 3)

import os
import threading
import time

from Plugins.Plugin import PluginDescriptor
from Screens.Screen import Screen
from Screens.MessageBox import MessageBox
from Screens.VirtualKeyBoard import VirtualKeyBoard
from Screens.Standby import TryQuitMainloop
from Components.ActionMap import ActionMap
from Components.Label import Label
from Components.Pixmap import Pixmap
from Components.ConfigList import ConfigListScreen
from Components.config import ConfigSelection, ConfigText, ConfigYesNo, getConfigListEntry
from enigma import eEPGCache, eTimer

try:
    from enigma import ePicLoad
except Exception:
    ePicLoad = None

try:
    from enigma import iPlayableService
except Exception:
    iPlayableService = None

try:
    from skin import loadSkin
except Exception:
    loadSkin = None

from . import PLUGIN_NAME, PLUGIN_VERSION
from .config_manager import load_config, save_config
from .languages import LANGUAGES, get_language_name, is_rtl_language
from .arabic_shaper import shape_rtl_text
from .ai_providers import PROVIDERS, _md5_hex, get_cached_translation, get_cache_stats, translate_epg_batch
from .tmdb_fetcher import clean_digitalb_title, detect_eutelsat16_bouquet, extract_original_title_from_desc, fetch_tmdb_metadata_and_poster
from .updater import check_remote_version, download_and_install_ipk
from .locale import t

PLUGIN_DIR = os.path.dirname(__file__)
SKIN_FILE = os.path.join(PLUGIN_DIR, "skin_fhd.xml")
if loadSkin is not None and os.path.exists(SKIN_FILE):
    try:
        loadSkin(SKIN_FILE)
    except Exception:
        pass

KEYMAP_FILE = os.path.join(PLUGIN_DIR, "keymap.xml")
if os.path.exists(KEYMAP_FILE):
    try:
        import keymapparser
        keymapparser.readKeymap(KEYMAP_FILE)
    except Exception:
        pass

_AUTO_SERVICE = None


_SETTINGS_CACHE = {"ts": 0.0, "data": {}}


def _read_enigma2_settings_map():
    now = time.time()
    if (now - _SETTINGS_CACHE.get("ts", 0.0)) < 5.0 and _SETTINGS_CACHE.get("data"):
        return _SETTINGS_CACHE["data"]
    data = {}
    settings_path = "/etc/enigma2/settings"
    try:
        if os.path.exists(settings_path):
            with open(settings_path, "r") as fp:
                for raw in fp:
                    line = raw.strip()
                    if not line or "=" not in line or line.startswith("#"):
                        continue
                    k, v = line.split("=", 1)
                    data[k.strip()] = v.strip()
    except Exception:
        pass
    _SETTINGS_CACHE["ts"] = now
    _SETTINGS_CACHE["data"] = data
    return data


def _safe_config_get(section, attr_name, default=None):
    if section is None or not attr_name:
        return default
    # Check ConfigSubsection.content.items first to avoid __getattr__ raising AttributeError/KeyError on OpenATV
    try:
        content = getattr(section, "content", None)
        items = getattr(content, "items", None) if content is not None else None
        if isinstance(items, dict):
            if attr_name in items:
                return items[attr_name]
            return default
    except Exception:
        pass
    try:
        return getattr(section, attr_name)
    except Exception:
        return default


def _safe_config_value(cfg_obj, default=None):
    if cfg_obj is None:
        return default
    try:
        return getattr(cfg_obj, "value")
    except Exception:
        return default


def _get_enigma_okbutton_mode():
    try:
        settings_map = _read_enigma2_settings_map()
        try:
            from Components.config import config
        except Exception:
            config = None

        usage = _safe_config_get(config, "usage", None) if config is not None else None
        misc = _safe_config_get(config, "misc", None) if config is not None else None

        # 1) OpenPLi: config.usage.okbutton_mode
        ok_cfg = _safe_config_get(usage, "okbutton_mode", None)
        if ok_cfg is not None:
            val = _safe_config_value(ok_cfg, "")
            norm = str(val or "").strip().lower()
            if norm:
                return norm
        if "config.usage.okbutton_mode" in settings_map:
            norm = str(settings_map.get("config.usage.okbutton_mode") or "").strip().lower()
            if norm:
                return norm

        # 2) OpenATV 7.x / OE-Alliance: config.usage.ok_is_channelselection (boolean)
        ok_cs_cfg = _safe_config_get(usage, "ok_is_channelselection", None)
        if ok_cs_cfg is not None:
            val = _safe_config_value(ok_cs_cfg, False)
            if val is True or str(val).strip().lower() in ("true", "1", "yes", "on"):
                return "servicelist"
        cs_raw = str(settings_map.get("config.usage.ok_is_channelselection") or "").strip().lower()
        if cs_raw in ("true", "1", "yes", "on"):
            return "servicelist"

        # 3) OpenATV ButtonSetup / Hotkey assignment for OK button
        for sub_name, settings_key in (
            ("ButtonSetup", "config.misc.ButtonSetup.ok"),
            ("hotkey", "config.misc.hotkey.ok"),
        ):
            sub_cfg = _safe_config_get(misc, sub_name, None)
            btn_ok = _safe_config_get(sub_cfg, "ok", None)
            raw_btn = ""
            if btn_ok is not None:
                raw_btn = str(_safe_config_value(btn_ok, "") or "").strip().lower()
            if not raw_btn and settings_key in settings_map:
                raw_btn = str(settings_map.get(settings_key) or "").strip().lower()
            if raw_btn and any(tok in raw_btn for tok in ("servicelist", "channel", "bouquet", "openservice")):
                return "servicelist"

        return "infobar"
    except Exception:
        return "infobar"


def _is_ok_channel_list_mode():
    val = _get_enigma_okbutton_mode()
    if val in ("0", "false", "no", "off", "infobar", "showinfobar", "standard", ""):
        return False
    if val in ("1", "2", "true", "yes", "on") or "service" in val or "channel" in val or "list" in val or "bouquet" in val:
        return True
    return False


def _get_native_infobar_inst():
    try:
        from Screens.InfoBar import InfoBar
        return getattr(InfoBar, "instance", None)
    except Exception:
        return None


def _hide_native_infobar_for_overlay(cfg):
    if not bool((cfg or {}).get("auto_hide_infobar", True)):
        return False
    inst = _get_native_infobar_inst()
    if inst is None:
        return False
    was_shown = False
    try:
        if getattr(inst, "shown", False):
            was_shown = True
            inst.hide()
    except Exception:
        pass
    try:
        sib = getattr(inst, "secondInfoBarScreen", None)
        if sib is not None and getattr(sib, "shown", False):
            sib.hide()
    except Exception:
        pass
    return was_shown


def _restore_native_infobar_after_overlay(was_shown, cfg, service_ref=None):
    if not was_shown or not bool((cfg or {}).get("auto_hide_infobar", True)):
        return
    inst = _get_native_infobar_inst()
    if inst is None:
        return
    if service_ref is not None:
        service_ref._suppress_infobar_sync = True
    try:
        inst.show()
    except Exception:
        pass
    finally:
        if service_ref is not None:
            service_ref._suppress_infobar_sync = False


def _format_text(cfg, text, force_rtl=None):
    if not text:
        return ""
    if force_rtl is None:
        force_rtl = is_rtl_language(cfg.get("target_lang", "ar")) or cfg.get("ui_lang", "ar") == "ar"
    if force_rtl and bool(cfg.get("arabic_reshaping", False)):
        return shape_rtl_text(text, enabled=True)
    return text


def _is_already_target_language(target_lang, title, short_desc, ext_desc):
    sample = u"%s %s %s" % (title or u"", short_desc or u"", ext_desc or u"")
    sample = sample.strip()
    if not sample:
        return False
    letters = [ch for ch in sample if ch.isalpha()]
    if len(letters) < 4:
        return False
    if target_lang in ("ar", "fa", "ur", "ku"):
        ar_cnt = sum(1 for ch in letters if u"\u0600" <= ch <= u"\u06FF")
        return (float(ar_cnt) / float(len(letters))) >= 0.45
    if target_lang in ("ru", "uk", "bg", "sr"):
        cy_cnt = sum(1 for ch in letters if u"\u0400" <= ch <= u"\u04FF")
        return (float(cy_cnt) / float(len(letters))) >= 0.45
    return False


def _fmt_ev_time(begin_ts, dur):
    if not begin_ts:
        return ""
    t1 = time.strftime("%H:%M", time.localtime(begin_ts))
    t2 = time.strftime("%H:%M", time.localtime(begin_ts + (dur or 0)))
    return "%s - %s" % (t1, t2)


def _compose_epg_block(title, short_desc, ext_desc):
    t_str = (title or u"").strip()
    s_str = (short_desc or u"").strip()
    e_str = (ext_desc or u"").strip()
    parts = []
    if t_str:
        parts.append(t_str)
    if s_str and s_str != t_str and (s_str not in t_str):
        if not e_str or not e_str.startswith(s_str):
            parts.append(s_str)
    if e_str and e_str != t_str and e_str != s_str:
        parts.append(e_str)
    return u"\n\n".join(parts)


def _read_upcoming_epg(session, max_events=8):
    service = session.nav.getCurrentService()
    ref = session.nav.getCurrentlyPlayingServiceReference()
    ch_name = "Live TV"
    if service:
        info = service.info()
        if info:
            ch_name = info.getName() or ch_name
    epg = eEPGCache.getInstance()
    ref_str = ref.toString() if ref else ""
    events = []
    seen_begins = set()

    if epg and ref_str:
        try:
            now_ts = int(time.time())
            # IBDTSE = EventId(I), BeginTime(B), Duration(D), Title(T), ShortDesc(S), ExtendedDesc(E)
            rows = epg.lookupEvent(["IBDTSE", (ref_str, 0, now_ts, 720)])
            if rows and isinstance(rows, (list, tuple)):
                for row in rows:
                    if not row or len(row) < 6:
                        continue
                    _eid, begin_ts, dur, ev_title, ev_short, ev_ext = row[:6]
                    if not ev_title and not ev_short and not ev_ext:
                        continue
                    b_ts = begin_ts or 0
                    try:
                        eid_int = int(_eid or 0)
                    except Exception:
                        eid_int = 0
                    seen_begins.add(b_ts)
                    events.append({
                        "event_id": eid_int,
                        "begin": b_ts,
                        "time": _fmt_ev_time(b_ts, dur or 0),
                        "title": ev_title or "",
                        "short": ev_short or "",
                        "ext": ev_ext or "",
                    })
                    if len(events) >= max_events:
                        break
        except Exception:
            events = []

    if events:
        events.sort(key=lambda x: x.get("begin", 0))

    if len(events) < 3 and epg and ref:
        try:
            cur_q_ts = -1
            if not events:
                ev0 = epg.lookupEventTime(ref, -1, 0)
                if ev0:
                    b0 = ev0.getBeginTime() or 0
                    d0 = ev0.getDuration() or 0
                    try:
                        eid0 = int(ev0.getEventId() or 0)
                    except Exception:
                        eid0 = 0
                    t0, s0, e0 = ev0.getEventName() or "", ev0.getShortDescription() or "", ev0.getExtendedDescription() or ""
                    if t0 or s0 or e0:
                        seen_begins.add(b0)
                        events.append({"event_id": eid0, "begin": b0, "time": _fmt_ev_time(b0, d0), "title": t0, "short": s0, "ext": e0, "dur": d0})
                        cur_q_ts = b0 + d0 + 30
            else:
                last_ev = events[-1]
                cur_q_ts = (last_ev.get("begin", 0) or int(time.time())) + 3600

            for offset in (1, 0):
                try:
                    evx = epg.lookupEventTime(ref, -1, offset)
                    if evx:
                        bx = evx.getBeginTime() or 0
                        if bx not in seen_begins:
                            dx = evx.getDuration() or 0
                            try:
                                eidx = int(evx.getEventId() or 0)
                            except Exception:
                                eidx = 0
                            tx, sx, ex = evx.getEventName() or "", evx.getShortDescription() or "", evx.getExtendedDescription() or ""
                            if tx or sx or ex:
                                seen_begins.add(bx)
                                events.append({"event_id": eidx, "begin": bx, "time": _fmt_ev_time(bx, dx), "title": tx, "short": sx, "ext": ex, "dur": dx})
                                cur_q_ts = max(cur_q_ts, bx + dx + 30)
                except Exception:
                    pass

            if len(events) < 3 and cur_q_ts > 0:
                for _hop in range(2):
                    if len(events) >= 3:
                        break
                    evn = epg.lookupEventTime(ref, cur_q_ts, 0)
                    if not evn:
                        break
                    bn = evn.getBeginTime() or 0
                    dn = evn.getDuration() or 0
                    if bn in seen_begins or bn <= 0:
                        cur_q_ts += 1800
                        continue
                    try:
                        eidn = int(evn.getEventId() or 0)
                    except Exception:
                        eidn = 0
                    tn, sn, en = evn.getEventName() or "", evn.getShortDescription() or "", evn.getExtendedDescription() or ""
                    if tn or sn or en:
                        seen_begins.add(bn)
                        events.append({"event_id": eidn, "begin": bn, "time": _fmt_ev_time(bn, dn), "title": tn, "short": sn, "ext": en, "dur": dn})
                    cur_q_ts = bn + max(60, dn) + 30
        except Exception:
            pass

    if events:
        events.sort(key=lambda x: x.get("begin", 0))

    cur_ev = events[0] if len(events) >= 1 else {"event_id": 0, "begin": 0, "time": "", "title": "", "short": "", "ext": ""}
    next_ev = events[1] if len(events) >= 2 else {"event_id": 0, "begin": 0, "time": "", "title": "", "short": "", "ext": ""}
    return {
        "ref": ref_str,
        "channel": ch_name,
        "event_id": cur_ev.get("event_id", 0),
        "begin": cur_ev.get("begin", 0),
        "time": cur_ev.get("time", ""),
        "title": cur_ev.get("title", ""),
        "short": cur_ev.get("short", ""),
        "ext": cur_ev.get("ext", ""),
        "next_time": next_ev.get("time", ""),
        "next_title": next_ev.get("title", ""),
        "next_short": next_ev.get("short", ""),
        "events": events,
    }


def _compact_overlay_body(text, max_chars=340, max_lines=6):
    raw = (text or u"").replace(u"\r\n", u"\n").replace(u"\r", u"\n").strip()
    if not raw:
        return u""
    lines = [ln.strip() for ln in raw.split(u"\n") if ln.strip()]
    # Compact long vertical actor/cast lists (e.g. Pink International EPG puts each actor on its own line)
    if len(lines) > 3:
        compacted = []
        short_run = []
        for ln in lines:
            if len(ln) <= 36 and "." not in ln and "," not in ln:
                short_run.append(ln)
            else:
                if short_run:
                    compacted.append(u" · ".join(short_run))
                    short_run = []
                compacted.append(ln)
        if short_run:
            compacted.append(u" · ".join(short_run))
        lines = compacted
    if len(lines) > max_lines:
        lines = lines[:max_lines - 1] + [u" · ".join(lines[max_lines - 1:])]
    joined = u"\n".join(lines).strip()
    if len(joined) > max_chars:
        cut = joined[:max_chars].rsplit(u" ", 1)[0].rstrip(u".,;:· ")
        joined = (cut if len(cut) >= int(max_chars * 0.55) else joined[:max_chars].rstrip()) + u"..."
    return joined


def _load_poster_to_widget(screen_obj, widget_name, poster_file, width=248, height=372):
    try:
        widget = screen_obj[widget_name]
    except Exception:
        widget = None
    if widget is None:
        return
    if getattr(widget, "instance", None) is not None:
        try:
            widget.instance.setPixmap(None)
        except Exception:
            pass
    if not poster_file or not os.path.exists(poster_file):
        try:
            widget.hide()
        except Exception:
            pass
        return
    try:
        widget.show()
    except Exception:
        pass
    # Strictly decode and scale through ePicLoad so raw full-res posters never overflow & overlap adjacent widgets
    if ePicLoad is not None and getattr(widget, "instance", None) is not None:
        try:
            if not hasattr(screen_obj, "_picloads"):
                screen_obj._picloads = {}
            picload = ePicLoad()
            sc = [1, 1]
            try:
                from Components.AVSwitch import AVSwitch
                sc = AVSwitch().getFramebufferScale()
            except Exception:
                sc = [1, 1]
            picload.setPara([int(width), int(height), int(sc[0]), int(sc[1]), False, 1, "#00000000"])
            def _on_decoded(picInfo=None):
                try:
                    ptr = picload.getData()
                    if ptr is not None and getattr(widget, "instance", None) is not None:
                        widget.instance.setPixmap(ptr)
                except Exception:
                    pass
            conn = None
            try:
                conn = picload.PictureData.connect(_on_decoded)
            except Exception:
                try:
                    picload.PictureData.get().append(_on_decoded)
                except Exception:
                    pass
            screen_obj._picloads[widget_name] = (picload, conn)
            picload.startDecode(poster_file)
            return
        except Exception:
            pass
    # Fallback ONLY when ePicLoad is unavailable
    if getattr(widget, "instance", None) is not None:
        try:
            if hasattr(widget.instance, "setScale"):
                widget.instance.setScale(1)
            widget.instance.setPixmapFromFile(poster_file)
        except Exception:
            pass


def _enrich_event_result_with_tmdb(ev, res_item, tmdb_res, bouquet_fallback=""):
    out = dict(res_item or {})
    raw_t = (ev.get("title") or "").strip()
    raw_s = (ev.get("short") or "").strip()
    extracted_orig = extract_original_title_from_desc(raw_s, ev.get("ext", ""))
    # Detect swapped EPG (e.g. Cinemax HD / Arena Sport putting synopsis in ev_title and movie name in ev_short)
    swapped_eit = bool(len(raw_t) > 55 and 2 <= len(raw_s) <= 45 and not raw_s.startswith("(") and "/" not in raw_s)
    if swapped_eit:
        s_tr = (out.get("short_desc") or "").strip()
        t_tr = (out.get("title") or "").strip()
        if len(t_tr) > 55:
            if not (out.get("ext_desc") or "").strip() or len(out.get("ext_desc") or "") < len(t_tr):
                out["ext_desc"] = t_tr
            out["title"] = (s_tr if (s_tr and len(s_tr) <= 55) else raw_s)
            out["short_desc"] = ""

    if tmdb_res and tmdb_res.get("found"):
        eng_title = tmdb_res.get("english_title") or extracted_orig or tmdb_res.get("clean_title") or raw_t
        wiki_or_tmdb_tr = (tmdb_res.get("target_title") or "").strip()
        tr_title = wiki_or_tmdb_tr or (out.get("title") or "").strip()
        # Clean overly long/sentence headline if TMDB/IMDb/Wiki provided a real crisp movie title
        if len(tr_title) > 70 and eng_title and len(eng_title) <= 55:
            tr_title = wiki_or_tmdb_tr or eng_title
        tr_overview = (tmdb_res.get("target_overview") or "").strip() or (out.get("ext_desc") or "").strip() or (out.get("short_desc") or "").strip()
        eng_overview = (tmdb_res.get("english_overview") or "").strip()
        if eng_title and tr_title and tr_title.lower() != eng_title.lower() and eng_title.lower() not in tr_title.lower():
            display_title = u"%s (%s)" % (tr_title, eng_title)
        else:
            display_title = tr_title or eng_title
        meta_parts = []
        b_tag = tmdb_res.get("bouquet") or bouquet_fallback
        if b_tag:
            meta_parts.append(b_tag)
        if eng_title:
            meta_parts.append(eng_title)
        if tmdb_res.get("year"):
            meta_parts.append(tmdb_res.get("year"))
        if tmdb_res.get("rating"):
            meta_parts.append(u"★ %s" % tmdb_res.get("rating"))
        out["title"] = display_title
        out["short_desc"] = u" · ".join(meta_parts) if meta_parts else (out.get("short_desc") or "")
        out["ext_desc"] = tr_overview or eng_overview or ev.get("ext", "")
        src_lbl = out.get("engine") or tmdb_res.get("source", "TMDB")
        if "EPG" in src_lbl or "Offline" in src_lbl:
            src_lbl = tmdb_res.get("source", "TMDB")
        out["engine"] = "%s [%s]" % (src_lbl, eng_title) if eng_title else src_lbl
        out["cached"] = bool(out.get("cached") and tmdb_res.get("cached"))
        out["tmdb"] = tmdb_res
    else:
        if extracted_orig:
            t_cur = (out.get("title") or "").strip()
            if t_cur and extracted_orig.lower() not in t_cur.lower():
                out["title"] = u"%s (%s)" % (t_cur, extracted_orig)
            elif not t_cur:
                out["title"] = extracted_orig
            meta_tag = u"%s · %s" % (bouquet_fallback, extracted_orig) if bouquet_fallback else extracted_orig
            s_cur = (out.get("short_desc") or "").strip()
            out["short_desc"] = u"%s · %s" % (meta_tag, s_cur) if s_cur else meta_tag
        elif bouquet_fallback:
            s_cur = (out.get("short_desc") or "").strip()
            if bouquet_fallback not in s_cur:
                out["short_desc"] = u"%s · %s" % (bouquet_fallback, s_cur) if s_cur else bouquet_fallback
    return out


def _translate_events_with_tmdb(cfg, events, channel_name="", service_ref=""):
    if not events:
        return [], None
    cur_ev = events[0]
    extracted_orig = extract_original_title_from_desc(cur_ev.get("short", ""), cur_ev.get("ext", ""))
    bouquet_name, bouquet_lang = detect_eutelsat16_bouquet(
        channel_name, service_ref, cur_ev.get("title", ""), cur_ev.get("short", ""), cur_ev.get("ext", "")
    )

    priority_events = events[:4]
    tmdb_slots = {}
    batch_box = {"results": []}
    d_mode = str(cfg.get("poster_display_mode", "osd") or "osd").strip().lower()
    posters_active = bool(cfg.get("tmdb_enabled", True)) and d_mode != "disabled"

    def fetch_poster_slot(idx, ev_item):
        if idx >= 3 or not posters_active:
            return
        try:
            tmdb_slots[idx] = fetch_tmdb_metadata_and_poster(
                cfg,
                ev_item.get("title", ""),
                ev_item.get("short", ""),
                ev_item.get("ext", ""),
                channel_name=channel_name,
                service_ref=service_ref,
                event_id=int(ev_item.get("event_id", 0) or 0)
            )
        except Exception:
            tmdb_slots[idx] = None

    def run_priority_batch():
        try:
            batch_box["results"] = translate_epg_batch(cfg, priority_events, src_lang=bouquet_lang)
        except Exception:
            batch_box["results"] = []

    poster_threads = []
    if posters_active:
        for i in range(min(3, len(priority_events))):
            th_p = threading.Thread(target=fetch_poster_slot, args=(i, priority_events[i]))
            th_p.daemon = True
            th_p.start()
            poster_threads.append(th_p)

    # Translation runs as a single batch HTTP call and gets dedicated budget
    th_b = threading.Thread(target=run_priority_batch)
    th_b.daemon = True
    th_b.start()
    th_b.join(18.0)

    if poster_threads:
        poster_deadline = time.time() + 8.0
        for th_p in poster_threads:
            rem = poster_deadline - time.time()
            if rem > 0.05:
                th_p.join(rem)

    raw_results = batch_box.get("results") or []
    if not raw_results:
        fallback_list = []
        for idx, ev_item in enumerate(priority_events):
            if idx < 2:
                try:
                    fallback_list.append(translate_epg_batch(cfg, [ev_item], src_lang=bouquet_lang)[0])
                    continue
                except Exception:
                    pass
            fallback_list.append({
                "title": ev_item.get("title", ""),
                "short_desc": ev_item.get("short", ""),
                "ext_desc": ev_item.get("ext", ""),
                "engine": "EPG (Offline)",
                "cached": False,
            })
        raw_results = fallback_list

    # Second-chance AI-guided poster lookup if parallel poster missed but AI returned official English title
    if posters_active:
        retry_threads = []
        def retry_slot(idx, ev_item, ai_t, ai_y):
            try:
                res_ai = fetch_tmdb_metadata_and_poster(
                    cfg,
                    ev_item.get("title", ""),
                    ev_item.get("short", ""),
                    ev_item.get("ext", ""),
                    channel_name=channel_name,
                    service_ref=service_ref,
                    ai_title=ai_t,
                    ai_year=ai_y,
                    event_id=int(ev_item.get("event_id", 0) or 0)
                )
                if res_ai and res_ai.get("found"):
                    tmdb_slots[idx] = res_ai
            except Exception:
                pass
        for idx, ev_item in enumerate(priority_events[:3]):
            if (not tmdb_slots.get(idx) or not tmdb_slots[idx].get("found")) and idx < len(raw_results):
                ai_t = (raw_results[idx].get("ai_english_title") or "").strip()
                ai_y = (raw_results[idx].get("ai_year") or "").strip()
                if ai_t and len(ai_t) >= 2:
                    th_r = threading.Thread(target=retry_slot, args=(idx, ev_item, ai_t, ai_y))
                    th_r.daemon = True
                    th_r.start()
                    retry_threads.append(th_r)
        if retry_threads:
            r_deadline = time.time() + 6.0
            for th_r in retry_threads:
                rem = r_deadline - time.time()
                if rem > 0.05:
                    th_r.join(rem)

    combined = []
    for idx, ev_item in enumerate(priority_events[:3]):
        base_r = raw_results[idx] if idx < len(raw_results) else {
            "title": ev_item.get("title", ""),
            "short_desc": ev_item.get("short", ""),
            "ext_desc": ev_item.get("ext", ""),
            "engine": "EPG",
        }
        enriched = _enrich_event_result_with_tmdb(ev_item, base_r, tmdb_slots.get(idx), bouquet_fallback=bouquet_name)
        combined.append(enriched)

    cur_tmdb = tmdb_slots.get(0)
    if not cur_tmdb or not cur_tmdb.get("found"):
        cur_tmdb = ({"found": False, "extracted_original": extracted_orig, "bouquet": bouquet_name} if (extracted_orig or bouquet_name) else None)
    return combined, cur_tmdb


class EpgTranslatorLiveBanner(Screen):
    skin = """<screen name="EpgTranslatorLiveBanner" position="70,516" size="1780,520" title="Live EPG Mini-Banner" flags="wfNoBorder" zPosition="10" backgroundColor="#0b111e">
    <eLabel position="0,0" size="1780,4" backgroundColor="#f59e0b" zPosition="1" />
    <eLabel position="0,4" size="1780,60" backgroundColor="#111a2e" zPosition="-1" />
    <widget name="banner_engine" position="28,12" size="820,44" font="Regular;24" halign="left" valign="center" foregroundColor="#10b981" transparent="1" />
    <widget name="banner_channel" position="860,12" size="892,44" font="Regular;28" halign="right" valign="center" foregroundColor="#f59e0b" transparent="1" />
    <eLabel position="0,66" size="1780,1" backgroundColor="#1e293b" zPosition="1" />

    <!-- Current Event Poster (Left) + Clear Unclipped Title & Synopsis (Right) -->
    <widget name="banner_poster" position="24,74" size="196,288" zPosition="2" alphatest="blend" scale="1" transparent="1" />
    <widget name="banner_title" position="236,72" size="1270,92" font="Regular;28" halign="right" valign="top" foregroundColor="#fde68a" transparent="1" />
    <widget name="banner_now_tag" position="1520,74" size="232,50" font="Regular;26" halign="right" valign="top" foregroundColor="#fbbf24" transparent="1" />
    <widget name="banner_body" position="236,168" size="1516,196" font="Regular;26" halign="right" valign="top" foregroundColor="#ffffff" transparent="1" />

    <eLabel position="0,372" size="1780,1" backgroundColor="#1e293b" zPosition="1" />
    <eLabel position="0,373" size="1780,147" backgroundColor="#0f172a" zPosition="-1" />

    <!-- Dual Upcoming Posters (Next + After Next) + Translated Next Program -->
    <widget name="banner_next_poster" position="24,382" size="84,126" zPosition="2" alphatest="blend" scale="1" transparent="1" />
    <widget name="banner_third_poster" position="126,382" size="84,126" zPosition="2" alphatest="blend" scale="1" transparent="1" />
    <widget name="banner_next" position="236,382" size="1270,130" font="Regular;24" halign="right" valign="top" foregroundColor="#f8fafc" transparent="1" />
    <widget name="banner_next_tag" position="1520,382" size="232,54" font="Regular;26" halign="right" valign="top" foregroundColor="#f59e0b" transparent="1" />
  </screen>"""

    def __init__(self, session):
        Screen.__init__(self, session)
        self["banner_engine"] = Label("")
        self["banner_channel"] = Label("")
        self["banner_poster"] = Pixmap()
        self["banner_title"] = Label("")
        self["banner_now_tag"] = Label("")
        self["banner_body"] = Label("")
        self["banner_next_poster"] = Pixmap()
        self["banner_third_poster"] = Pixmap()
        self["banner_next_tag"] = Label("")
        self["banner_next"] = Label("")
        self.hide_timer = eTimer()
        try:
            self.hide_conn = self.hide_timer.timeout.connect(self.hideBanner)
        except Exception:
            self.hide_timer.callback.append(self.hideBanner)

    def showTranslated(self, cfg, channel, time_str, res, next_ev=None, next_res=None, third_res=None, duration_sec=8):
        ui_lang = cfg.get("ui_lang", "ar")
        lang_name = get_language_name(cfg.get("target_lang", "ar"))
        engine = res.get("engine", "Auto")
        cache_tag = " [SQLite 0ms]" if res.get("cached") else ""
        self["banner_engine"].setText("%s%s -> %s" % (engine, cache_tag, lang_name))
        ch_line = "%s  (%s)" % (channel, time_str) if time_str else channel
        self["banner_channel"].setText(_format_text(cfg, ch_line))
        self["banner_now_tag"].setText(_format_text(cfg, t(ui_lang, "now_playing"), force_rtl=(ui_lang == "ar")))

        cur_title = (res.get("title") or "").strip()
        self["banner_title"].setText(_format_text(cfg, _compact_overlay_body(cur_title, max_chars=115, max_lines=2)))
        s_txt = (res.get("short_desc") or "").strip()
        e_txt = (res.get("ext_desc") or "").strip()
        if s_txt and e_txt:
            if e_txt == s_txt or e_txt.startswith(s_txt[:35]):
                body_text = e_txt
            elif s_txt.startswith(e_txt[:35]):
                body_text = s_txt
            else:
                body_text = u"%s\n%s" % (s_txt, e_txt)
        else:
            body_text = e_txt or s_txt or cur_title
        self["banner_body"].setText(_format_text(cfg, _compact_overlay_body(body_text, max_chars=235, max_lines=4)))

        self["banner_next_tag"].setText(_format_text(cfg, t(ui_lang, "next_event"), force_rtl=(ui_lang == "ar")))
        if next_res and (next_res.get("title") or next_res.get("short_desc") or next_res.get("ext_desc")):
            nt = (next_res.get("title") or next_res.get("short_desc") or "").strip()
            ns = (next_res.get("ext_desc") or next_res.get("short_desc") or "").strip()
            n_time = (next_ev or {}).get("time", "")
            n_head = u"(%s) %s" % (n_time, nt) if n_time else nt
            n_line = u"%s\n%s" % (n_head, ns) if (ns and ns != nt and not nt.startswith(ns[:25])) else n_head
            self["banner_next"].setText(_format_text(cfg, _compact_overlay_body(n_line, max_chars=170, max_lines=3)))
        else:
            self["banner_next"].setText(_format_text(cfg, u"—"))

        self.show()
        d_mode = str(cfg.get("poster_display_mode", "osd") or "osd").strip().lower()
        posters_active = bool(cfg.get("tmdb_enabled", True)) and d_mode != "disabled"
        poster_now = ((res.get("tmdb") or {}).get("poster_file", "") if isinstance(res, dict) else "") if posters_active else ""
        poster_next = ((next_res.get("tmdb") or {}).get("poster_file", "") if isinstance(next_res, dict) else "") if posters_active else ""
        poster_third = ((third_res.get("tmdb") or {}).get("poster_file", "") if isinstance(third_res, dict) else "") if posters_active else ""
        _load_poster_to_widget(self, "banner_poster", poster_now, width=196, height=288)
        _load_poster_to_widget(self, "banner_next_poster", poster_next, width=84, height=126)
        _load_poster_to_widget(self, "banner_third_poster", poster_third, width=84, height=126)

        self.hide_timer.stop()
        if duration_sec > 0:
            self.hide_timer.start(int(duration_sec) * 1000, True)

    def hideBanner(self):
        self.hide_timer.stop()
        self.hide()


class EpgTranslatorSecondInfoBar(Screen):
    skin = """<screen name="EpgTranslatorSecondInfoBar" position="60,80" size="1800,920" title="Epg translator ai mizouh1984 - SecondInfoBar" flags="wfNoBorder" zPosition="12" backgroundColor="#0b111e">
    <eLabel position="0,0" size="1800,4" backgroundColor="#f59e0b" zPosition="1" />
    <eLabel position="0,4" size="1800,74" backgroundColor="#111a2e" zPosition="-1" />
    <widget name="sb_engine" position="32,14" size="810,52" font="Regular;24" halign="left" valign="center" foregroundColor="#10b981" transparent="1" />
    <widget name="sb_channel" position="860,14" size="908,52" font="Regular;32" halign="right" valign="center" foregroundColor="#f59e0b" transparent="1" />
    <eLabel position="0,78" size="1800,2" backgroundColor="#1e293b" zPosition="1" />

    <!-- Row 1: Current Event Poster + Full Translated Info -->
    <eLabel position="0,84" size="1800,418" backgroundColor="#0d1526" zPosition="-1" />
    <widget name="sb_now_poster" position="32,100" size="256,384" zPosition="2" alphatest="blend" scale="1" transparent="1" />
    <widget name="sb_now_title" position="310,94" size="1154,92" font="Regular;28" halign="right" valign="top" foregroundColor="#ffffff" transparent="1" />
    <widget name="sb_now_header" position="1480,96" size="288,52" font="Regular;26" halign="right" valign="top" foregroundColor="#fbbf24" transparent="1" />
    <widget name="sb_now_meta" position="310,190" size="1458,38" font="Regular;23" halign="right" valign="center" foregroundColor="#10b981" transparent="1" />
    <widget name="sb_now_body" position="310,232" size="1458,256" font="Regular;26" halign="right" valign="top" foregroundColor="#e2e8f0" transparent="1" />

    <eLabel position="0,506" size="1800,2" backgroundColor="#1e293b" zPosition="1" />

    <!-- Row 2: Dual Upcoming Event Posters + Next Translated Event Info -->
    <eLabel position="0,508" size="1800,366" backgroundColor="#0f172a" zPosition="-1" />
    <widget name="sb_next_poster" position="32,524" size="220,330" zPosition="2" alphatest="blend" scale="1" transparent="1" />
    <widget name="sb_third_poster" position="276,524" size="152,228" zPosition="2" alphatest="blend" scale="1" transparent="1" />
    <widget name="sb_third_label" position="272,760" size="160,96" font="Regular;20" halign="center" valign="top" foregroundColor="#94a3b8" transparent="1" />
    <widget name="sb_next_title" position="450,518" size="1014,88" font="Regular;26" halign="right" valign="top" foregroundColor="#ffffff" transparent="1" />
    <widget name="sb_next_header" position="1480,520" size="288,52" font="Regular;26" halign="right" valign="top" foregroundColor="#f59e0b" transparent="1" />
    <widget name="sb_next_meta" position="450,610" size="1318,36" font="Regular;22" halign="right" valign="center" foregroundColor="#38bdf8" transparent="1" />
    <widget name="sb_next_body" position="450,650" size="1318,214" font="Regular;25" halign="right" valign="top" foregroundColor="#cbd5e1" transparent="1" />

    <eLabel position="0,874" size="1800,46" backgroundColor="#0e1628" zPosition="-1" />
    <widget name="sb_footer" position="32,880" size="1736,34" font="Regular;22" halign="center" valign="center" foregroundColor="#94a3b8" transparent="1" />
  </screen>"""

    def __init__(self, session, service_ref=None):
        Screen.__init__(self, session)
        self._service = service_ref
        self._hid_native_infobar = False
        self["sb_engine"] = Label("")
        self["sb_channel"] = Label("")
        self["sb_now_poster"] = Pixmap()
        self["sb_now_title"] = Label("")
        self["sb_now_header"] = Label("")
        self["sb_now_meta"] = Label("")
        self["sb_now_body"] = Label("")
        self["sb_next_poster"] = Pixmap()
        self["sb_third_poster"] = Pixmap()
        self["sb_third_label"] = Label("")
        self["sb_next_title"] = Label("")
        self["sb_next_header"] = Label("")
        self["sb_next_meta"] = Label("")
        self["sb_next_body"] = Label("")
        self["sb_footer"] = Label("")

        self.hide_timer = eTimer()
        try:
            self.hide_conn = self.hide_timer.timeout.connect(self._onAutoTimeout)
        except Exception:
            self.hide_timer.callback.append(self._onAutoTimeout)

        self["actions"] = ActionMap(["OkCancelActions", "ColorActions", "NumberActions", "EPGSelectActions"], {
            "ok": self.hideSecondBar,
            "cancel": self.hideSecondBar,
            "red": self.hideSecondBar,
            "0": self._switchToMiniBar,
            "info": self._switchToMiniBar,
        }, -2)

    def _onAutoTimeout(self):
        self.hideSecondBar(restore_infobar=False)

    def _switchToMiniBar(self):
        self.hideSecondBar(restore_infobar=False)
        if self._service is not None:
            self._service.toggleBannerNow()

    def showEvents(self, cfg, channel, time_str, res_now, next_ev=None, res_next=None, third_ev=None, res_third=None, duration_sec=18):
        if not self._hid_native_infobar:
            self._hid_native_infobar = _hide_native_infobar_for_overlay(cfg)
        ui_lang = cfg.get("ui_lang", "ar")
        lang_name = get_language_name(cfg.get("target_lang", "ar"))
        engine = res_now.get("engine", "Auto")
        t_mode = str(cfg.get("trigger_mode", "auto") or "auto").strip().lower()
        trig_tag = "[OK Long]" if (t_mode == "ok_long" or (t_mode == "auto" and _is_ok_channel_list_mode())) else "[2x OK]"
        self["sb_engine"].setText("%s -> %s  %s" % (engine, lang_name, trig_tag))
        ch_line = "%s  (%s)" % (channel, time_str) if time_str else channel
        self["sb_channel"].setText(_format_text(cfg, ch_line))

        self["sb_now_header"].setText(_format_text(cfg, t(ui_lang, "now_playing"), force_rtl=(ui_lang == "ar")))
        self["sb_now_title"].setText(_format_text(cfg, _compact_overlay_body(res_now.get("title", ""), max_chars=115, max_lines=2)))
        s_now = (res_now.get("short_desc") or "").strip()
        e_now = (res_now.get("ext_desc") or "").strip()
        if s_now and len(s_now) <= 95 and s_now != e_now:
            self["sb_now_meta"].setText(_format_text(cfg, s_now))
            now_body = e_now or s_now
        else:
            self["sb_now_meta"].setText("")
            now_body = e_now or s_now
        self["sb_now_body"].setText(_format_text(cfg, _compact_overlay_body(now_body, max_chars=345, max_lines=6)))

        n_time = (next_ev or {}).get("time", "")
        next_hdr = u"%s %s" % (t(ui_lang, "next_event"), ("· " + n_time) if n_time else "")
        self["sb_next_header"].setText(_format_text(cfg, next_hdr, force_rtl=(ui_lang == "ar")))
        if res_next:
            raw_nt = res_next.get("title", "") or (next_ev or {}).get("title", "")
            self["sb_next_title"].setText(_format_text(cfg, _compact_overlay_body(raw_nt, max_chars=105, max_lines=2)))
            s_next = (res_next.get("short_desc") or "").strip()
            e_next = (res_next.get("ext_desc") or "").strip()
            if s_next and len(s_next) <= 90 and s_next != e_next:
                self["sb_next_meta"].setText(_format_text(cfg, s_next))
                next_body = e_next or s_next
            else:
                self["sb_next_meta"].setText("")
                next_body = e_next or s_next
            self["sb_next_body"].setText(_format_text(cfg, _compact_overlay_body(next_body, max_chars=250, max_lines=5)))
        else:
            self["sb_next_title"].setText(_format_text(cfg, u"—"))
            self["sb_next_meta"].setText("")
            self["sb_next_body"].setText("")

        footer_txt = (
            u"اضغط OK أو EXIT للإغلاق  ·  زر 0 أو INFO لإظهار الميني بار السفلي"
            if ui_lang == "ar"
            else u"Press OK or EXIT to close  ·  Press 0 or INFO for bottom Mini-Bar"
        )
        self["sb_footer"].setText(_format_text(cfg, footer_txt, force_rtl=(ui_lang == "ar")))

        self.show()
        d_mode = str(cfg.get("poster_display_mode", "osd") or "osd").strip().lower()
        posters_active = bool(cfg.get("tmdb_enabled", True)) and d_mode != "disabled"
        p_now = ((res_now.get("tmdb") or {}).get("poster_file", "") if isinstance(res_now, dict) else "") if posters_active else ""
        p_next = ((res_next.get("tmdb") or {}).get("poster_file", "") if isinstance(res_next, dict) else "") if posters_active else ""
        p_third = ((res_third.get("tmdb") or {}).get("poster_file", "") if isinstance(res_third, dict) else "") if posters_active else ""
        _load_poster_to_widget(self, "sb_now_poster", p_now, width=256, height=384)
        _load_poster_to_widget(self, "sb_next_poster", p_next, width=220, height=330)
        _load_poster_to_widget(self, "sb_third_poster", p_third, width=152, height=228)
        if p_third and res_third and res_third.get("title"):
            self["sb_third_label"].setText(_format_text(cfg, res_third.get("title", "")))
        else:
            self["sb_third_label"].setText("")

        self.hide_timer.stop()
        if duration_sec > 0:
            self.hide_timer.start(int(duration_sec) * 1000, True)

    def hideSecondBar(self, restore_infobar=True):
        self.hide_timer.stop()
        try:
            self.hide()
        except Exception:
            pass
        if restore_infobar and self._hid_native_infobar:
            was_shown = self._hid_native_infobar
            self._hid_native_infobar = False
            _restore_native_infobar_after_overlay(was_shown, load_config(), service_ref=self._service)
        elif not restore_infobar:
            self._hid_native_infobar = False


class EpgAutoTranslatorService(object):
    def __init__(self, session):
        self.session = session
        self.banner = None
        self.second_bar = None
        self.last_event_sig = ""
        self._last_batch_cache = {}
        self._inflight_lock = threading.Lock()
        self._inflight_events = {}
        self._last_ok_ts = 0.0
        self._hook_installed = False
        self._hook_retries = 0
        self._overlay_req_id = 0
        self._suppress_infobar_sync = False
        self._ui_lock = threading.Lock()
        self._ui_queue = []

        self.zap_timer = eTimer()
        try:
            self.zap_conn = self.zap_timer.timeout.connect(self._on_zap_settled)
        except Exception:
            self.zap_timer.callback.append(self._on_zap_settled)

        self.ui_timer = eTimer()
        try:
            self.ui_conn = self.ui_timer.timeout.connect(self._apply_ui)
        except Exception:
            self.ui_timer.callback.append(self._apply_ui)

        self.hook_timer = eTimer()
        try:
            self.hook_conn = self.hook_timer.timeout.connect(self._install_double_ok_hook)
        except Exception:
            self.hook_timer.callback.append(self._install_double_ok_hook)
        self.hook_timer.start(2500, True)

        try:
            if hasattr(session.nav, "event"):
                session.nav.event.append(self._on_nav_event)
        except Exception:
            pass

    def _on_ok_long(self):
        cfg = load_config()
        if not bool(cfg.get("double_ok_secondbar", True)):
            return
        t_mode = str(cfg.get("trigger_mode", "auto") or "auto").strip().lower()
        if t_mode == "infobar_sync":
            return
        self.showSecondInfoBarNow()

    def _on_native_infobar_show(self):
        if self._suppress_infobar_sync:
            return
        if self.second_bar is not None and getattr(self.second_bar, "shown", False):
            return
        cfg = load_config()
        d_mode = str(cfg.get("poster_display_mode", "osd") or "osd").strip().lower()
        if d_mode == "skin_feed":
            # Skin Feed Mode: translate & export posters silently in background without opening LiveBanner over native InfoBar
            self._on_zap_settled(force_show=False, background_only=True)
            return
        if not self._can_show_banner():
            return
        if not bool(cfg.get("sync_with_infobar", True)):
            return
        if int(cfg.get("auto_banner_seconds", 8) or 0) <= 0:
            return
        if self.banner is not None and getattr(self.banner, "shown", False):
            return
        self._on_zap_settled(force_show=True)

    def _install_double_ok_hook(self):
        if self._hook_installed:
            return
        try:
            from Screens.InfoBar import InfoBar
            inst = getattr(InfoBar, "instance", None)
            if inst is None:
                if self._hook_retries < 20:
                    self._hook_retries += 1
                    self.hook_timer.start(2500, True)
                return

            self.refresh_hooks()
            self._hook_installed = True
        except Exception:
            if self._hook_retries < 20:
                self._hook_retries += 1
                self.hook_timer.start(3500, True)

    def refresh_hooks(self):
        try:
            from Screens.InfoBar import InfoBar
            inst = getattr(InfoBar, "instance", None)
            if inst is None:
                return

            service = self
            cfg = load_config()
            t_mode = str(cfg.get("trigger_mode", "auto") or "auto").strip().lower()
            d_mode = str(cfg.get("poster_display_mode", "osd") or "osd").strip().lower()
            double_ok_enabled = bool(cfg.get("double_ok_secondbar", True))
            channel_list_active = _is_ok_channel_list_mode()
            intercept_short_ok = double_ok_enabled and (d_mode != "skin_feed") and (
                t_mode == "double_ok" or (t_mode == "auto" and not channel_list_active)
            )
            long_ok_active = double_ok_enabled and (t_mode != "infobar_sync")

            if not hasattr(inst, "_epg_orig_toggle"):
                inst._epg_orig_toggle = getattr(inst, "toggleShow", None)
            if not hasattr(inst, "_epg_orig_comp_actions"):
                inst._epg_orig_comp_actions = {}

            orig_toggle = getattr(inst, "_epg_orig_toggle", None)

            # Capture original component actions once before any patch
            try:
                for key in list(inst.keys()):
                    comp = inst[key]
                    if hasattr(comp, "actions") and isinstance(comp.actions, dict):
                        skey = str(key)
                        if "toggleShow" in comp.actions and (skey, "toggleShow") not in inst._epg_orig_comp_actions:
                            inst._epg_orig_comp_actions[(skey, "toggleShow")] = (comp, comp.actions["toggleShow"])
                        if "showSecondInfoBar" in comp.actions and (skey, "showSecondInfoBar") not in inst._epg_orig_comp_actions:
                            inst._epg_orig_comp_actions[(skey, "showSecondInfoBar")] = (comp, comp.actions["showSecondInfoBar"])
            except Exception:
                pass

            if intercept_short_ok:
                if orig_toggle is not None and not getattr(inst, "_epg_double_ok_patched", False):
                    def wrapped_toggleShow(*args, **kwargs):
                        cur_cfg = load_config()
                        cur_mode = str(cur_cfg.get("trigger_mode", "auto") or "auto").strip().lower()
                        cur_dmode = str(cur_cfg.get("poster_display_mode", "osd") or "osd").strip().lower()
                        # OpenATV 7.6+ / OE-Alliance / Skin Feed safety: never intercept short OK when Channel List or Skin Feed is active
                        if cur_dmode == "skin_feed" or cur_mode in ("ok_long", "infobar_sync") or (cur_mode == "auto" and _is_ok_channel_list_mode()):
                            return orig_toggle(*args, **kwargs)
                        if not bool(cur_cfg.get("double_ok_secondbar", True)):
                            return orig_toggle(*args, **kwargs)
                        if service.second_bar is not None and getattr(service.second_bar, "shown", False):
                            service.second_bar.hideSecondBar()
                            return
                        now = time.time()
                        if (now - service._last_ok_ts) <= 3.0:
                            service._last_ok_ts = 0.0
                            service.showSecondInfoBarNow()
                            return
                        service._last_ok_ts = now
                        return orig_toggle(*args, **kwargs)

                    inst._epg_double_ok_patched = True
                    inst.toggleShow = wrapped_toggleShow
                    try:
                        for (skey, act_name), (comp, orig_fn) in list(inst._epg_orig_comp_actions.items()):
                            if not (hasattr(comp, "actions") and isinstance(comp.actions, dict)):
                                continue
                            if act_name == "toggleShow":
                                comp.actions["toggleShow"] = wrapped_toggleShow
                            elif act_name == "showSecondInfoBar":
                                def make_sb_wrapper(fn_orig):
                                    def wrapped_sb(*a, **kw):
                                        cur_cfg = load_config()
                                        cur_mode = str(cur_cfg.get("trigger_mode", "auto") or "auto").strip().lower()
                                        cur_dmode = str(cur_cfg.get("poster_display_mode", "osd") or "osd").strip().lower()
                                        if cur_dmode != "skin_feed" and bool(cur_cfg.get("double_ok_secondbar", True)) and cur_mode != "infobar_sync" and not (cur_mode == "auto" and _is_ok_channel_list_mode()):
                                            service.showSecondInfoBarNow()
                                            return
                                        return fn_orig(*a, **kw)
                                    return wrapped_sb
                                comp.actions["showSecondInfoBar"] = make_sb_wrapper(orig_fn)
                    except Exception:
                        pass
            else:
                # OpenATV safe mode / ok_long / infobar_sync: leave toggleShow untouched, or restore originals if patched earlier
                if getattr(inst, "_epg_double_ok_patched", False):
                    if orig_toggle is not None:
                        inst.toggleShow = orig_toggle
                    try:
                        for (_skey, act_name), (comp, orig_fn) in list(inst._epg_orig_comp_actions.items()):
                            if hasattr(comp, "actions") and isinstance(comp.actions, dict) and act_name in comp.actions:
                                comp.actions[act_name] = orig_fn
                    except Exception:
                        pass
                    inst._epg_double_ok_patched = False

            # Attach non-conflicting OK Long listener (flags="l") so Channel List on short OK stays untouched
            try:
                existing_keys = list(inst.keys()) if hasattr(inst, "keys") else []
                if long_ok_active and "EpgTranslatorLongOkActions" not in existing_keys:
                    act_map = ActionMap(["EpgTranslatorLongOkActions"], {
                        "openPosterOverlayLong": service._on_ok_long,
                    }, -5)
                    inst["EpgTranslatorLongOkActions"] = act_map
                    if not getattr(act_map, "bound", False) and hasattr(act_map, "execBegin"):
                        try:
                            act_map.execBegin()
                        except Exception:
                            pass
                    inst._epg_long_ok_attached = True
                elif "EpgTranslatorLongOkActions" in existing_keys:
                    act_map = inst["EpgTranslatorLongOkActions"]
                    if hasattr(act_map, "setEnabled"):
                        try:
                            act_map.setEnabled(bool(long_ok_active))
                        except Exception:
                            pass
                    inst._epg_long_ok_attached = bool(long_ok_active)
            except Exception:
                pass

            # Attach InfoBar.onShow sync so Mini-Bar appears smoothly alongside Native InfoBar when opened
            if not getattr(inst, "_epg_infobar_sync_patched", False):
                try:
                    if hasattr(inst, "onShow") and isinstance(inst.onShow, list):
                        if service._on_native_infobar_show not in inst.onShow:
                            inst.onShow.append(service._on_native_infobar_show)
                    inst._epg_infobar_sync_patched = True
                except Exception:
                    pass
        except Exception:
            pass

    def _on_nav_event(self, event):
        try:
            if iPlayableService is not None and event in (iPlayableService.evStart, iPlayableService.evUpdatedEventInfo):
                if self.banner is not None:
                    self.banner.hideBanner()
                if self.second_bar is not None:
                    self.second_bar.hideSecondBar(restore_infobar=False)
                cfg = load_config()
                delay_ms = max(1, min(10, int(cfg.get("zap_delay_seconds", 2) or 2))) * 1000
                self.zap_timer.stop()
                self.zap_timer.start(delay_ms, True)
        except Exception:
            pass

    def _schedule_ui(self, fn):
        with self._ui_lock:
            self._ui_queue.append(fn)
        self.ui_timer.start(30, True)

    def _apply_ui(self):
        while True:
            fn = None
            with self._ui_lock:
                if self._ui_queue:
                    fn = self._ui_queue.pop(0)
            if fn is None:
                break
            try:
                fn()
            except Exception:
                pass

    def _ensure_banner(self):
        if self.banner is None:
            try:
                self.banner = self.session.instantiateDialog(EpgTranslatorLiveBanner)
            except Exception:
                self.banner = None
        return self.banner

    def _ensure_second_bar(self):
        if self.second_bar is None:
            try:
                self.second_bar = self.session.instantiateDialog(EpgTranslatorSecondInfoBar, service_ref=self)
            except Exception:
                self.second_bar = None
        return self.second_bar

    def _can_show_banner(self):
        cur = getattr(self.session, "current_dialog", None)
        if cur is None:
            return True
        name = cur.__class__.__name__
        return name in ("InfoBar", "InfoBarSummary")

    def _make_sig(self, cfg, ev_pack):
        ev_fp = _md5_hex(u"%s|%s|%s" % (ev_pack.get("title", ""), ev_pack.get("short", ""), ev_pack.get("ext", "")))
        return "%s|%s|%s|%s|%s" % (
            ev_pack.get("ref", ""),
            ev_pack.get("begin", 0),
            cfg.get("target_lang", "ar"),
            cfg.get("provider", "gemini"),
            ev_fp
        )

    def _store_batch_cache(self, sig, ev_pack, results):
        if not results:
            return
        eng0 = str((results[0] or {}).get("engine") or "").strip()
        if eng0 in ("EPG", "EPG (Offline)", "Empty"):
            return
        if len(self._last_batch_cache) >= 8:
            self._last_batch_cache.clear()
        self._last_batch_cache[sig] = (ev_pack, results)

    def _translate_shared_sig(self, sig, cfg, ev_pack):
        cached_entry = self._last_batch_cache.get(sig)
        if cached_entry:
            return cached_entry[1]
        is_owner = False
        with self._inflight_lock:
            ev_wait = self._inflight_events.get(sig)
            if ev_wait is None:
                ev_wait = threading.Event()
                self._inflight_events[sig] = ev_wait
                is_owner = True
        if not is_owner:
            ev_wait.wait(22.0)
            cached_entry = self._last_batch_cache.get(sig)
            if cached_entry:
                return cached_entry[1]
        try:
            events = ev_pack.get("events", [])
            results, _tmdb = _translate_events_with_tmdb(
                cfg, events, channel_name=ev_pack.get("channel", ""), service_ref=ev_pack.get("ref", "")
            )
            if results:
                self._store_batch_cache(sig, ev_pack, results)
            return results
        finally:
            if is_owner:
                ev_wait.set()
                with self._inflight_lock:
                    if self._inflight_events.get(sig) is ev_wait:
                        self._inflight_events.pop(sig, None)

    def _on_zap_settled(self, force_show=False, background_only=False):
        cfg = load_config()
        d_mode = str(cfg.get("poster_display_mode", "osd") or "osd").strip().lower()
        if d_mode == "skin_feed":
            background_only = True
        if not force_show and not background_only and not cfg.get("auto_translate_on_zap", True):
            return
        if background_only and not cfg.get("auto_translate_on_zap", True) and not cfg.get("tmdb_enabled", True):
            return
        batch_limit = max(5, min(10, int(cfg.get("batch_size", 8) or 8)))
        ev_pack = _read_upcoming_epg(self.session, max_events=batch_limit)
        events = ev_pack.get("events", [])
        if not events:
            return
        if not background_only and bool(cfg.get("skip_same_lang", True)) and _is_already_target_language(
            cfg.get("target_lang", "ar"), ev_pack.get("title", ""), ev_pack.get("short", ""), ev_pack.get("ext", "")
        ):
            return
        sig = self._make_sig(cfg, ev_pack)
        if not force_show and sig == self.last_event_sig and sig in self._last_batch_cache:
            return
        self.last_event_sig = sig
        cached_hit = self._last_batch_cache.get(sig)
        if force_show and not background_only and cached_hit:
            results = cached_hit[1]
            res_now = results[0]
            res_next = results[1] if len(results) > 1 else None
            res_third = results[2] if len(results) > 2 else None
            ev_next = events[1] if len(events) > 1 else None
            duration = int(cfg.get("auto_banner_seconds", 8) or 0)
            if duration > 0 and self._can_show_banner():
                banner = self._ensure_banner()
                if banner is not None:
                    banner.showTranslated(
                        cfg, ev_pack.get("channel", ""), ev_pack.get("time", ""),
                        res_now, next_ev=ev_next, next_res=res_next, third_res=res_third, duration_sec=duration
                    )
            return

        def worker():
            try:
                results = self._translate_shared_sig(sig, cfg, ev_pack)
                if not results or background_only:
                    return
                res_now = results[0]
                res_next = results[1] if len(results) > 1 else None
                res_third = results[2] if len(results) > 2 else None
                ev_next = events[1] if len(events) > 1 else None
                duration = int(cfg.get("auto_banner_seconds", 8) or 0)
                if duration <= 0:
                    return
                def show_ui():
                    if not self._can_show_banner():
                        return
                    if self.second_bar is not None and getattr(self.second_bar, "shown", False):
                        return
                    banner = self._ensure_banner()
                    if banner is not None:
                        banner.showTranslated(
                            cfg,
                            ev_pack.get("channel", ""),
                            ev_pack.get("time", ""),
                            res_now,
                            next_ev=ev_next,
                            next_res=res_next,
                            third_res=res_third,
                            duration_sec=duration
                        )
                self._schedule_ui(show_ui)
            except Exception:
                pass

        th = threading.Thread(target=worker)
        th.daemon = True
        th.start()

    def _build_instant_preview(self, cfg, ev_pack):
        events = ev_pack.get("events", [])
        ui_lang = cfg.get("ui_lang", "ar")
        bouquet_name, _bl = detect_eutelsat16_bouquet(
            ev_pack.get("channel", ""), ev_pack.get("ref", ""), ev_pack.get("title", ""), ev_pack.get("short", ""), ev_pack.get("ext", "")
        )
        preview = []
        loading_msg = t(ui_lang, "translating")
        for idx, ev_item in enumerate(events[:3]):
            c_hit = get_cached_translation(cfg, ev_item.get("title", ""), ev_item.get("short", ""), ev_item.get("ext", ""))
            if c_hit:
                preview.append(c_hit)
            else:
                orig_ext = (ev_item.get("ext") or ev_item.get("short") or "").strip()
                preview.append({
                    "title": ev_item.get("title", ""),
                    "short_desc": bouquet_name,
                    "ext_desc": (u"%s\n%s" % (loading_msg, orig_ext)) if (idx == 0 and orig_ext) else (loading_msg if idx == 0 else orig_ext),
                    "engine": "AI Loading...",
                    "cached": False,
                })
        return preview

    def _show_target_overlay(self, use_second_bar=False):
        cfg = load_config()
        batch_limit = max(5, min(10, int(cfg.get("batch_size", 8) or 8)))
        ev_pack = _read_upcoming_epg(self.session, max_events=batch_limit)
        events = ev_pack.get("events", [])
        if not events:
            return
        sig = self._make_sig(cfg, ev_pack)
        duration = max(12 if use_second_bar else 8, int(cfg.get("auto_banner_seconds", 8) or 8))
        self._overlay_req_id += 1
        req_id = self._overlay_req_id

        def present_results(results):
            res_now = results[0]
            res_next = results[1] if len(results) > 1 else None
            res_third = results[2] if len(results) > 2 else None
            ev_next = events[1] if len(events) > 1 else None
            ev_third = events[2] if len(events) > 2 else None
            if use_second_bar:
                if self.banner is not None:
                    self.banner.hideBanner()
                sb = self._ensure_second_bar()
                if sb is not None:
                    sb.showEvents(
                        cfg,
                        ev_pack.get("channel", ""),
                        ev_pack.get("time", ""),
                        res_now,
                        next_ev=ev_next,
                        res_next=res_next,
                        third_ev=ev_third,
                        res_third=res_third,
                        duration_sec=max(20, duration)
                    )
            else:
                if self.second_bar is not None:
                    self.second_bar.hideSecondBar(restore_infobar=False)
                banner = self._ensure_banner()
                if banner is not None:
                    banner.showTranslated(
                        cfg,
                        ev_pack.get("channel", ""),
                        ev_pack.get("time", ""),
                        res_now,
                        next_ev=ev_next,
                        next_res=res_next,
                        third_res=res_third,
                        duration_sec=duration
                    )

        cached_entry = self._last_batch_cache.get(sig)
        if cached_entry:
            present_results(cached_entry[1])
            return

        # Open overlay IMMEDIATELY with SQLite cache / loading indicator so 2x OK never appears unresponsive
        present_results(self._build_instant_preview(cfg, ev_pack))

        def worker():
            try:
                results = self._translate_shared_sig(sig, cfg, ev_pack)
                if not results:
                    return
                def update_open_overlay():
                    if req_id != self._overlay_req_id:
                        return
                    if use_second_bar and self.second_bar is not None and not getattr(self.second_bar, "shown", False):
                        return
                    if (not use_second_bar) and self.banner is not None and not getattr(self.banner, "shown", False):
                        return
                    present_results(results)
                self._schedule_ui(update_open_overlay)
            except Exception:
                pass

        th = threading.Thread(target=worker)
        th.daemon = True
        th.start()

    def toggleBannerNow(self):
        if self.banner is not None and getattr(self.banner, "shown", False):
            self.banner.hideBanner()
            return
        self._show_target_overlay(use_second_bar=False)

    def showSecondInfoBarNow(self):
        if self.second_bar is not None and getattr(self.second_bar, "shown", False):
            self.second_bar.hideSecondBar()
            return
        self._show_target_overlay(use_second_bar=True)


class EpgTranslatorSetup(ConfigListScreen, Screen):
    skin = """<screen name="EpgTranslatorSetup" position="0,0" size="1920,1080" title="Epg translator ai mizouh1984 Setup" flags="wfNoBorder" backgroundColor="#0b111e">
    <eLabel position="0,0" size="1920,108" backgroundColor="#111a2e" zPosition="-1" />
    <eLabel position="0,108" size="1920,2" backgroundColor="#1e293b" zPosition="1" />
    <widget name="setup_header" position="60,22" size="1800,64" font="Regular;36" halign="right" valign="center" foregroundColor="#f59e0b" transparent="1" />

    <eLabel position="120,145" size="1680,775" backgroundColor="#111a2e" zPosition="-1" />
    <widget name="config" position="160,175" size="1600,640" itemHeight="54" font="Regular;28" scrollbarMode="showOnDemand" transparent="1" />
    <widget name="hint_label" position="160,830" size="1600,72" font="Regular;26" halign="right" valign="center" foregroundColor="#fbbf24" transparent="1" />

    <eLabel position="0,972" size="1920,108" backgroundColor="#0e1628" zPosition="-1" />
    <widget name="key_red" position="90,998" size="380,52" font="Regular;28" halign="right" valign="center" foregroundColor="#f8fafc" transparent="1" />
    <eLabel position="484,1005" size="28,38" backgroundColor="#ef4444" zPosition="1" />
    <widget name="key_green" position="580,998" size="380,52" font="Regular;28" halign="right" valign="center" foregroundColor="#f8fafc" transparent="1" />
    <eLabel position="974,1005" size="28,38" backgroundColor="#10b981" zPosition="1" />
    <widget name="key_blue" position="1080,998" size="540,52" font="Regular;28" halign="right" valign="center" foregroundColor="#f8fafc" transparent="1" />
    <eLabel position="1634,1005" size="28,38" backgroundColor="#3b82f6" zPosition="1" />
  </screen>"""

    def __init__(self, session):
        Screen.__init__(self, session)
        self.cfg = load_config()
        self.ui_lang = self.cfg.get("ui_lang", "ar")
        self["setup_header"] = Label(self._fmt(t(self.ui_lang, "setup_title")))
        cnt, hits = get_cache_stats()
        hint = "%s  [DB: %d | Hits: %d]" % (t(self.ui_lang, "keys_hint"), cnt, hits)
        self["hint_label"] = Label(self._fmt(hint))
        self["key_red"] = Label(self._fmt(t(self.ui_lang, "btn_close")))
        self["key_green"] = Label(self._fmt(u"حفظ / Save"))
        self["key_blue"] = Label(self._fmt(u"إدخال مفتاح AI / VirtualKeyBoard"))

        self.list = []
        ConfigListScreen.__init__(self, self.list, session=session)
        self._build_items()

        self["actions"] = ActionMap(["SetupActions", "ColorActions"], {
            "cancel": self.keyCancel,
            "red": self.keyCancel,
            "green": self.keySave,
            "save": self.keySave,
            "blue": self.openKeyBoard,
            "ok": self.openKeyBoard,
        }, -2)

    def _fmt(self, text):
        return _format_text(self.cfg, text, force_rtl=(self.ui_lang == "ar"))

    def _build_items(self):
        provider_choices = [(k, v["label"]) for k, v in PROVIDERS.items()]
        lang_choices = [(code, "%s (%s)" % (name_en, code)) for (code, name_en, _native, _rtl) in LANGUAGES]
        banner_choices = [("0", "0s (Background Cache Only)"), ("5", "5s"), ("8", "8s"), ("12", "12s"), ("15", "15s")]
        delay_choices = [("1", "1s"), ("2", "2s (Recommended)"), ("3", "3s"), ("5", "5s")]
        batch_choices = [("5", "5 Events"), ("6", "6 Events"), ("8", "8 Events (Recommended)"), ("10", "10 Events")]

        poster_choices = [
            ("auto", "Auto (/media/hdd -> /media/usb -> /tmp)"),
            ("/media/hdd/poster", "/media/hdd/poster"),
            ("/media/usb/poster", "/media/usb/poster"),
            ("/tmp/poster", "/tmp/poster"),
        ]

        export_choices = [
            ("/tmp/poster", "/tmp/poster (RAM / Standard Skins)"),
            ("/media/hdd/poster", "/media/hdd/poster (HDD Shared Cache)"),
            ("/media/usb/poster", "/media/usb/poster (USB Shared Cache)"),
            ("/media/hdd/xtraEvent/poster", "/media/hdd/xtraEvent/poster (xtraEvent)"),
            ("/media/usb/xtraEvent/poster", "/media/usb/xtraEvent/poster (xtraEvent USB)"),
            ("same", "Same as Main Poster Path Only"),
            ("none", "Disabled (No Extra Export Copy)"),
        ]

        display_mode_choices = [
            ("osd", "Inside Plugin OSD (Banner + 2xOK + Export)"),
            ("skin_feed", "Skin Feed / Background (Silent Export Only)"),
            ("disabled", "Disabled (No Poster Fetch)"),
        ]

        trigger_choices = [
            ("auto", "Auto (OpenATV OK-Mode Safe / OK Long + 2xOK)"),
            ("ok_long", "OK Long + 0/INFO (Keep Short OK Untouched)"),
            ("infobar_sync", "Auto with Native InfoBar + 0/INFO Only"),
            ("double_ok", "Legacy 2x OK + OK Long"),
        ]

        self.cfg_provider = ConfigSelection(default=self.cfg.get("provider", "gemini"), choices=provider_choices)
        self.cfg_model = ConfigText(default=str(self.cfg.get("model", "gemini-2.5-flash")), fixed_size=False)
        cur_key = self.cfg.get("api_keys", {}).get(self.cfg.get("provider", "gemini"), "")
        self.cfg_apikey = ConfigText(default=str(cur_key), fixed_size=False)
        self.cfg_tmdb_enabled = ConfigYesNo(default=bool(self.cfg.get("tmdb_enabled", True)))
        cur_dmode = str(self.cfg.get("poster_display_mode", "osd") or "osd").strip().lower()
        if cur_dmode not in ("osd", "skin_feed", "disabled"):
            cur_dmode = "osd"
        self.cfg_poster_display_mode = ConfigSelection(default=cur_dmode, choices=display_mode_choices)
        self.cfg_sanitize_titles = ConfigYesNo(default=bool(self.cfg.get("sanitize_titles", True)))
        self.cfg_double_ok = ConfigYesNo(default=bool(self.cfg.get("double_ok_secondbar", True)))
        cur_tmode = str(self.cfg.get("trigger_mode", "auto") or "auto").strip().lower()
        if cur_tmode not in ("auto", "ok_long", "infobar_sync", "double_ok"):
            cur_tmode = "auto"
        self.cfg_trigger_mode = ConfigSelection(default=cur_tmode, choices=trigger_choices)
        self.cfg_auto_hide_infobar = ConfigYesNo(default=bool(self.cfg.get("auto_hide_infobar", True)))
        self.cfg_sync_infobar = ConfigYesNo(default=bool(self.cfg.get("sync_with_infobar", True)))
        self.cfg_tmdb_key = ConfigText(default=str(self.cfg.get("api_keys", {}).get("tmdb", "")), fixed_size=False)
        cur_pdir = str(self.cfg.get("poster_dir", "auto") or "auto")
        if cur_pdir not in ("auto", "/media/hdd/poster", "/media/usb/poster", "/tmp/poster"):
            cur_pdir = "auto"
        self.cfg_poster_dir = ConfigSelection(default=cur_pdir, choices=poster_choices)
        cur_export = str(self.cfg.get("poster_export_path", "/tmp/poster") or "/tmp/poster").strip()
        if cur_export not in [c[0] for c in export_choices]:
            export_choices.insert(0, (cur_export, cur_export + " (Custom)"))
        self.cfg_poster_export_path = ConfigSelection(default=cur_export, choices=export_choices)
        self.cfg_free_fallback = ConfigYesNo(default=bool(self.cfg.get("fallback_free_no_key", True)))
        self.cfg_auto_zap = ConfigYesNo(default=bool(self.cfg.get("auto_translate_on_zap", True)))
        cur_delay = str(self.cfg.get("zap_delay_seconds", 2))
        if cur_delay not in ("1", "2", "3", "5"):
            cur_delay = "2"
        self.cfg_zap_delay = ConfigSelection(default=cur_delay, choices=delay_choices)
        cur_batch = str(self.cfg.get("batch_size", 8))
        if cur_batch not in ("5", "6", "8", "10"):
            cur_batch = "8"
        self.cfg_batch_size = ConfigSelection(default=cur_batch, choices=batch_choices)
        self.cfg_skip_same = ConfigYesNo(default=bool(self.cfg.get("skip_same_lang", True)))
        cur_sec = str(self.cfg.get("auto_banner_seconds", 8))
        if cur_sec not in ("0", "5", "8", "12", "15"):
            cur_sec = "8"
        self.cfg_banner_sec = ConfigSelection(default=cur_sec, choices=banner_choices)
        self.cfg_custom_url = ConfigText(default=str(self.cfg.get("custom_endpoint", "")), fixed_size=False)
        self.cfg_target = ConfigSelection(default=self.cfg.get("target_lang", "ar"), choices=lang_choices)
        self.cfg_ui_lang = ConfigSelection(default=self.cfg.get("ui_lang", "ar"), choices=[("ar", "العربية (Arabic)"), ("en", "English")])
        self.cfg_arabic = ConfigYesNo(default=bool(self.cfg.get("arabic_reshaping", False)))
        self.cfg_autoupdate = ConfigYesNo(default=bool(self.cfg.get("auto_update_check", True)))
        self.cfg_cache = ConfigYesNo(default=bool(self.cfg.get("cache_enabled", True)))

        self.list = [
            getConfigListEntry(self._fmt(t(self.ui_lang, "auto_zap")), self.cfg_auto_zap),
            getConfigListEntry(self._fmt(t(self.ui_lang, "trigger_mode")), self.cfg_trigger_mode),
            getConfigListEntry(self._fmt(t(self.ui_lang, "auto_hide_infobar")), self.cfg_auto_hide_infobar),
            getConfigListEntry(self._fmt(t(self.ui_lang, "sync_with_infobar")), self.cfg_sync_infobar),
            getConfigListEntry(self._fmt(t(self.ui_lang, "double_ok_bar")), self.cfg_double_ok),
            getConfigListEntry(self._fmt(t(self.ui_lang, "zap_delay")), self.cfg_zap_delay),
            getConfigListEntry(self._fmt(t(self.ui_lang, "banner_sec")), self.cfg_banner_sec),
            getConfigListEntry(self._fmt(t(self.ui_lang, "poster_display_mode")), self.cfg_poster_display_mode),
            getConfigListEntry(self._fmt(t(self.ui_lang, "tmdb_enabled")), self.cfg_tmdb_enabled),
            getConfigListEntry(self._fmt(t(self.ui_lang, "sanitize_titles")), self.cfg_sanitize_titles),
            getConfigListEntry(self._fmt(t(self.ui_lang, "tmdb_key")), self.cfg_tmdb_key),
            getConfigListEntry(self._fmt(t(self.ui_lang, "poster_dir")), self.cfg_poster_dir),
            getConfigListEntry(self._fmt(t(self.ui_lang, "poster_export_path")), self.cfg_poster_export_path),
            getConfigListEntry(self._fmt(t(self.ui_lang, "batch_size")), self.cfg_batch_size),
            getConfigListEntry(self._fmt(t(self.ui_lang, "skip_same_lang")), self.cfg_skip_same),
            getConfigListEntry(self._fmt(t(self.ui_lang, "cache_enabled")), self.cfg_cache),
            getConfigListEntry(self._fmt(t(self.ui_lang, "free_fallback")), self.cfg_free_fallback),
            getConfigListEntry(self._fmt(t(self.ui_lang, "provider")), self.cfg_provider),
            getConfigListEntry(self._fmt(t(self.ui_lang, "model")), self.cfg_model),
            getConfigListEntry(self._fmt(t(self.ui_lang, "api_key")), self.cfg_apikey),
            getConfigListEntry(self._fmt(t(self.ui_lang, "custom_url")), self.cfg_custom_url),
            getConfigListEntry(self._fmt(t(self.ui_lang, "target_lang")), self.cfg_target),
            getConfigListEntry(self._fmt(t(self.ui_lang, "ui_lang")), self.cfg_ui_lang),
            getConfigListEntry(self._fmt(t(self.ui_lang, "arabic_shape")), self.cfg_arabic),
            getConfigListEntry(self._fmt(t(self.ui_lang, "auto_update")), self.cfg_autoupdate),
        ]
        self["config"].list = self.list
        self["config"].l.setList(self.list)

    def openKeyBoard(self):
        cur = self["config"].getCurrent()
        if cur and isinstance(cur[1], ConfigText):
            self.session.openWithCallback(self._kbCallback, VirtualKeyBoard, title=cur[0], text=cur[1].value)

    def _kbCallback(self, result):
        if result is not None:
            cur = self["config"].getCurrent()
            if cur and isinstance(cur[1], ConfigText):
                cur[1].value = result
                self["config"].invalidateCurrent()

    def keySave(self):
        prov = self.cfg_provider.value
        prev_dmode = str(self.cfg.get("poster_display_mode", "osd") or "osd").strip().lower()
        new_dmode = str(self.cfg_poster_display_mode.value or "osd").strip().lower()
        self.cfg["provider"] = prov
        self.cfg["model"] = self.cfg_model.value.strip() or PROVIDERS[prov]["default_model"]
        self.cfg.setdefault("api_keys", {})[prov] = self.cfg_apikey.value.strip()
        self.cfg["api_keys"]["tmdb"] = self.cfg_tmdb_key.value.strip()
        self.cfg["poster_display_mode"] = new_dmode
        if new_dmode == "disabled":
            self.cfg["tmdb_enabled"] = False
        elif prev_dmode == "disabled" and new_dmode != "disabled":
            self.cfg["tmdb_enabled"] = True
        else:
            self.cfg["tmdb_enabled"] = bool(self.cfg_tmdb_enabled.value)
        self.cfg["sanitize_titles"] = bool(self.cfg_sanitize_titles.value)
        self.cfg["double_ok_secondbar"] = bool(self.cfg_double_ok.value)
        self.cfg["trigger_mode"] = self.cfg_trigger_mode.value
        self.cfg["auto_hide_infobar"] = bool(self.cfg_auto_hide_infobar.value)
        self.cfg["sync_with_infobar"] = bool(self.cfg_sync_infobar.value)
        self.cfg["poster_dir"] = self.cfg_poster_dir.value
        self.cfg["poster_export_path"] = self.cfg_poster_export_path.value
        self.cfg["fallback_free_no_key"] = bool(self.cfg_free_fallback.value)
        self.cfg["auto_translate_on_zap"] = bool(self.cfg_auto_zap.value)
        self.cfg["zap_delay_seconds"] = int(self.cfg_zap_delay.value)
        self.cfg["batch_size"] = int(self.cfg_batch_size.value)
        self.cfg["skip_same_lang"] = bool(self.cfg_skip_same.value)
        self.cfg["auto_banner_seconds"] = int(self.cfg_banner_sec.value)
        self.cfg["custom_endpoint"] = self.cfg_custom_url.value.strip()
        self.cfg["target_lang"] = self.cfg_target.value
        self.cfg["ui_lang"] = self.cfg_ui_lang.value
        self.cfg["arabic_reshaping"] = bool(self.cfg_arabic.value)
        self.cfg["auto_update_check"] = bool(self.cfg_autoupdate.value)
        self.cfg["cache_enabled"] = bool(self.cfg_cache.value)
        save_config(self.cfg)
        self.close(True)

    def keyCancel(self):
        self.close(False)


class EpgTranslatorMain(Screen):
    skin = """<screen name="EpgTranslatorMain" position="0,0" size="1920,1080" title="Epg translator ai mizouh1984" flags="wfNoBorder" backgroundColor="#0b111e">
    <!-- Top Broadcast Header -->
    <eLabel position="0,0" size="1920,108" backgroundColor="#111a2e" zPosition="-1" />
    <eLabel position="0,108" size="1920,2" backgroundColor="#1e293b" zPosition="1" />
    <widget name="header_title" position="540,22" size="1320,64" font="Regular;36" halign="right" valign="center" foregroundColor="#f8fafc" transparent="1" />
    <widget name="version_label" position="60,28" size="460,52" font="Regular;24" halign="left" valign="center" foregroundColor="#f59e0b" transparent="1" />

    <!-- Channel & Status Bar -->
    <eLabel position="56,128" size="1808,106" backgroundColor="#131d33" zPosition="-1" />
    <eLabel position="56,128" size="1808,1" backgroundColor="#1e293b" zPosition="1" />
    <widget name="channel_name" position="960,138" size="876,46" font="Regular;34" halign="right" valign="center" foregroundColor="#f59e0b" transparent="1" />
    <widget name="event_time" position="960,188" size="876,36" font="Regular;24" halign="right" valign="center" foregroundColor="#94a3b8" transparent="1" />
    <widget name="provider_status" position="86,138" size="844,44" font="Regular;26" halign="left" valign="center" foregroundColor="#10b981" transparent="1" />
    <widget name="bar_hint" position="86,186" size="844,40" font="Regular;24" halign="left" valign="center" foregroundColor="#fbbf24" transparent="1" />

    <!-- 3-Column EPG Layout: Original (Left), TMDB Poster (Center), Translated Arabic/Target (Right) -->
    <eLabel position="56,252" size="744,604" backgroundColor="#111a2e" zPosition="-1" />
    <eLabel position="820,252" size="280,604" backgroundColor="#111a2e" zPosition="-1" />
    <eLabel position="1120,252" size="744,604" backgroundColor="#111a2e" zPosition="-1" />

    <eLabel position="56,314" size="744,1" backgroundColor="#1e293b" zPosition="1" />
    <eLabel position="1120,314" size="744,1" backgroundColor="#1e293b" zPosition="1" />

    <widget name="orig_header" position="80,260" size="696,48" font="Regular;26" halign="left" valign="center" foregroundColor="#94a3b8" transparent="1" />
    <widget name="orig_body" position="80,328" size="696,512" font="Regular;30" halign="left" valign="top" foregroundColor="#e2e8f0" transparent="1" />

    <widget name="poster" position="836,268" size="248,372" zPosition="2" alphatest="blend" scale="1" transparent="1" />
    <widget name="tmdb_title" position="834,654" size="252,110" font="Regular;24" halign="center" valign="top" foregroundColor="#f59e0b" transparent="1" />
    <widget name="tmdb_info" position="834,772" size="252,68" font="Regular;22" halign="center" valign="center" foregroundColor="#10b981" transparent="1" />

    <widget name="trans_header" position="1144,260" size="696,48" font="Regular;26" halign="right" valign="center" foregroundColor="#f59e0b" transparent="1" />
    <widget name="trans_body" position="1144,328" size="696,512" font="Regular;34" halign="right" valign="top" foregroundColor="#ffffff" transparent="1" />

    <!-- Next Program Batch Strip -->
    <eLabel position="56,868" size="1808,92" backgroundColor="#131d33" zPosition="-1" />
    <eLabel position="56,868" size="1808,1" backgroundColor="#1e293b" zPosition="1" />
    <widget name="next_header" position="1540,874" size="296,80" font="Regular;28" halign="right" valign="center" foregroundColor="#f59e0b" transparent="1" />
    <widget name="next_title" position="84,874" size="1436,80" font="Regular;28" halign="right" valign="center" foregroundColor="#f8fafc" transparent="1" />

    <!-- Bottom Remote Key Bar (Red / Green / Yellow / Blue) -->
    <eLabel position="0,972" size="1920,108" backgroundColor="#0e1628" zPosition="-1" />
    <eLabel position="0,972" size="1920,2" backgroundColor="#1e293b" zPosition="1" />

    <widget name="key_red" position="90,998" size="330,52" font="Regular;28" halign="right" valign="center" foregroundColor="#f8fafc" transparent="1" />
    <eLabel position="434,1005" size="28,38" backgroundColor="#ef4444" zPosition="1" />

    <widget name="key_green" position="530,998" size="330,52" font="Regular;28" halign="right" valign="center" foregroundColor="#f8fafc" transparent="1" />
    <eLabel position="874,1005" size="28,38" backgroundColor="#10b981" zPosition="1" />

    <widget name="key_yellow" position="970,998" size="330,52" font="Regular;28" halign="right" valign="center" foregroundColor="#f8fafc" transparent="1" />
    <eLabel position="1314,1005" size="28,38" backgroundColor="#eab308" zPosition="1" />

    <widget name="key_blue" position="1410,998" size="390,52" font="Regular;28" halign="right" valign="center" foregroundColor="#f8fafc" transparent="1" />
    <eLabel position="1814,1005" size="28,38" backgroundColor="#3b82f6" zPosition="1" />
  </screen>"""

    def __init__(self, session):
        Screen.__init__(self, session)
        self.cfg = load_config()
        self.ui_lang = self.cfg.get("ui_lang", "ar")
        self.current_event = {"channel": "", "time": "", "title": "", "short": "", "ext": "", "events": []}
        self.pending_ipk_url = ""
        self._auto_update_checked = False

        self["header_title"] = Label("")
        self["version_label"] = Label("v%s | Full HD 1920x1080" % PLUGIN_VERSION)
        self["channel_name"] = Label("")
        self["event_time"] = Label("")
        self["provider_status"] = Label("")
        self["bar_hint"] = Label("")
        self["orig_header"] = Label("")
        self["orig_body"] = Label("")
        self["poster"] = Pixmap()
        self["tmdb_title"] = Label("")
        self["tmdb_info"] = Label("")
        self["trans_header"] = Label("")
        self["trans_body"] = Label("")
        self["next_header"] = Label("")
        self["next_title"] = Label("")
        self["key_red"] = Label("")
        self["key_green"] = Label("")
        self["key_yellow"] = Label("")
        self["key_blue"] = Label("")

        self.ui_timer = eTimer()
        try:
            self.ui_timer_conn = self.ui_timer.timeout.connect(self._apply_pending_ui)
        except Exception:
            self.ui_timer.callback.append(self._apply_pending_ui)
        self._ui_lock = threading.Lock()
        self._ui_queue = []
        self._hid_native_infobar = False

        self["actions"] = ActionMap(["OkCancelActions", "ColorActions", "NumberActions", "EPGSelectActions"], {
            "cancel": self._closeWithRestore,
            "red": self._closeWithRestore,
            "green": self.startTranslation,
            "ok": self.startTranslation,
            "yellow": self.checkOnlineUpdate,
            "blue": self.openSetup,
            "0": self.showLiveBarAndClose,
            "info": self.showLiveBarAndClose,
        }, -1)

        self.onLayoutFinish.append(self._initScreen)

    def _closeWithRestore(self):
        was_shown = self._hid_native_infobar
        self._hid_native_infobar = False
        self.close()
        if was_shown:
            _restore_native_infobar_after_overlay(True, self.cfg, service_ref=_AUTO_SERVICE)

    def _fmt(self, text, force_rtl=None):
        return _format_text(self.cfg, text, force_rtl=force_rtl)

    def _refreshLabels(self):
        self.cfg = load_config()
        self.ui_lang = self.cfg.get("ui_lang", "ar")
        self["header_title"].setText(self._fmt(t(self.ui_lang, "title"), force_rtl=(self.ui_lang == "ar")))
        self["bar_hint"].setText(self._fmt(t(self.ui_lang, "bar_hint"), force_rtl=(self.ui_lang == "ar")))
        self["orig_header"].setText(t(self.ui_lang, "original_epg"))
        self["trans_header"].setText(self._fmt(t(self.ui_lang, "translated_epg")))
        self["next_header"].setText(self._fmt(t(self.ui_lang, "next_event"), force_rtl=(self.ui_lang == "ar")))
        self["key_red"].setText(self._fmt(t(self.ui_lang, "btn_close"), force_rtl=(self.ui_lang == "ar")))
        self["key_green"].setText(self._fmt(t(self.ui_lang, "btn_translate"), force_rtl=(self.ui_lang == "ar")))
        self["key_yellow"].setText(self._fmt(t(self.ui_lang, "btn_update"), force_rtl=(self.ui_lang == "ar")))
        self["key_blue"].setText(self._fmt(t(self.ui_lang, "btn_setup"), force_rtl=(self.ui_lang == "ar")))
        prov = self.cfg.get("provider", "gemini")
        has_key = bool(self.cfg.get("api_keys", {}).get(prov, "").strip())
        mode_label = prov.upper() if (prov != "free" and has_key) else "FREE AUTO"
        lang_name = get_language_name(self.cfg.get("target_lang", "ar"))
        cnt, _hits = get_cache_stats()
        d_mode = str(self.cfg.get("poster_display_mode", "osd") or "osd").strip().lower()
        if d_mode == "disabled" or not bool(self.cfg.get("tmdb_enabled", True)):
            tmdb_tag = " [NoPoster]"
        elif d_mode == "skin_feed":
            tmdb_tag = "+TMDB[SkinFeed]"
        else:
            tmdb_tag = "+TMDB"
        self["provider_status"].setText("%s%s -> %s  [SQLite:%d]" % (mode_label, tmdb_tag, lang_name, cnt))

    def _initScreen(self):
        self._refreshLabels()
        if not self._hid_native_infobar:
            self._hid_native_infobar = _hide_native_infobar_for_overlay(self.cfg)
        self._loadCurrentChannelEpg()
        self.startTranslation()

        if bool(self.cfg.get("auto_update_check", True)) and not self._auto_update_checked:
            self._auto_update_checked = True
            self._checkUpdateSilentlyOnOpen()

    def _applyTmdbPanel(self, tmdb_res, raw_title, short_desc="", ext_desc=""):
        clean_t = clean_digitalb_title(raw_title) if bool(self.cfg.get("sanitize_titles", True)) else raw_title
        extracted_orig = extract_original_title_from_desc(short_desc, ext_desc)
        if tmdb_res and tmdb_res.get("found"):
            eng_title = tmdb_res.get("english_title") or extracted_orig or clean_t
            yr = tmdb_res.get("year") or ""
            rating = tmdb_res.get("rating") or ""
            label_txt = u"%s (%s)" % (eng_title, yr) if yr else eng_title
            self["tmdb_title"].setText(label_txt)
            info_parts = [tmdb_res.get("bouquet") or tmdb_res.get("source", "TMDB")]
            if rating:
                info_parts.append(u"★ %s" % rating)
            self["tmdb_info"].setText(u" · ".join(info_parts))
            _load_poster_to_widget(self, "poster", tmdb_res.get("poster_file", ""), width=248, height=372)
        else:
            disp_t = extracted_orig or clean_t
            self["tmdb_title"].setText(disp_t)
            b_name = (tmdb_res or {}).get("bouquet", "")
            self["tmdb_info"].setText((u"%s · Auto EPG" % b_name) if b_name else "Auto EPG Fallback")
            _load_poster_to_widget(self, "poster", "", width=248, height=372)

    def _loadCurrentChannelEpg(self):
        batch_limit = max(5, min(10, int(self.cfg.get("batch_size", 8) or 8)))
        ev = _read_upcoming_epg(self.session, max_events=batch_limit)
        self.current_event = ev
        self["channel_name"].setText(self._fmt(ev["channel"]))
        self["event_time"].setText(ev["time"])
        _load_poster_to_widget(self, "poster", "", width=248, height=372)
        if not ev["title"] and not ev["short"] and not ev["ext"]:
            self["orig_body"].setText(t(self.ui_lang, "no_epg"))
            self["tmdb_title"].setText("")
            self["tmdb_info"].setText("")
            self["next_title"].setText("")
        else:
            extracted_orig = extract_original_title_from_desc(ev.get("short", ""), ev.get("ext", ""))
            clean_t = clean_digitalb_title(ev["title"]) if bool(self.cfg.get("sanitize_titles", True)) else ev["title"]
            b_name, _ = detect_eutelsat16_bouquet(ev.get("channel", ""), ev.get("ref", ""), ev.get("title", ""), ev.get("short", ""), ev.get("ext", ""))
            self["tmdb_title"].setText(extracted_orig or clean_t)
            self["tmdb_info"].setText((u"%s · TMDB..." % b_name) if (b_name and bool(self.cfg.get("tmdb_enabled", True))) else ("TMDB Lookup..." if bool(self.cfg.get("tmdb_enabled", True)) else ""))
            self["orig_body"].setText(_compose_epg_block(ev["title"], ev["short"], ev["ext"]))
            if ev.get("next_title"):
                n_time = ev.get("next_time", "")
                nt = ev.get("next_title", "")
                self["next_title"].setText(u"(%s) %s" % (n_time, nt) if n_time else nt)

    def _schedule_ui(self, fn):
        with self._ui_lock:
            self._ui_queue.append(fn)
        self.ui_timer.start(30, True)

    def _apply_pending_ui(self):
        while True:
            fn = None
            with self._ui_lock:
                if self._ui_queue:
                    fn = self._ui_queue.pop(0)
            if fn is None:
                break
            try:
                fn()
            except Exception:
                pass

    def startTranslation(self, silent_header=False):
        events = self.current_event.get("events", [])
        if not events:
            return
        if not silent_header:
            cached_now = get_cached_translation(
                self.cfg,
                self.current_event.get("title", ""),
                self.current_event.get("short", ""),
                self.current_event.get("ext", "")
            )
            if cached_now:
                now_block = _compose_epg_block(cached_now.get("title", ""), cached_now.get("short_desc", ""), cached_now.get("ext_desc", ""))
                self["trans_body"].setText(self._fmt(now_block))
            else:
                self["trans_body"].setText(self._fmt(t(self.ui_lang, "translating")))

        def worker():
            try:
                results, tmdb_res = _translate_events_with_tmdb(
                    self.cfg,
                    events,
                    channel_name=self.current_event.get("channel", ""),
                    service_ref=self.current_event.get("ref", "")
                )
                res_now = results[0] if results else {}
                res_next = results[1] if len(results) > 1 else None
                ev_next = events[1] if len(events) > 1 else None
                def apply_ok():
                    self._applyTmdbPanel(
                        tmdb_res,
                        events[0].get("title", ""),
                        events[0].get("short", ""),
                        events[0].get("ext", "")
                    )
                    now_block = _compose_epg_block(res_now.get("title", ""), res_now.get("short_desc", ""), res_now.get("ext_desc", ""))
                    self["trans_body"].setText(self._fmt(now_block))
                    if res_next and (res_next.get("title") or res_next.get("short_desc")):
                        n_time = (ev_next or {}).get("time", "")
                        nt = res_next.get("title") or res_next.get("short_desc") or ""
                        self["next_title"].setText(self._fmt(u"(%s) %s" % (n_time, nt) if n_time else nt))
                self._schedule_ui(apply_ok)
            except Exception as exc:
                msg = str(exc)
                if not silent_header:
                    def apply_err():
                        self["trans_body"].setText(self._fmt(msg))
                    self._schedule_ui(apply_err)

        th = threading.Thread(target=worker)
        th.daemon = True
        th.start()

    def openSetup(self):
        self.session.openWithCallback(self._onSetupClosed, EpgTranslatorSetup)

    def _onSetupClosed(self, saved):
        self._refreshLabels()
        if saved:
            if _AUTO_SERVICE is not None:
                try:
                    _AUTO_SERVICE.refresh_hooks()
                except Exception:
                    pass
            self.startTranslation()

    def _checkUpdateSilentlyOnOpen(self):
        def worker():
            try:
                info = check_remote_version(self.cfg)
                if not info.get("has_update"):
                    return
                def prompt_update():
                    self.pending_ipk_url = info["ipk_url"]
                    prompt = "%s (v%s -> v%s)\n%s" % (
                        t(self.ui_lang, "update_available"),
                        info["current_version"],
                        info["remote_version"],
                        info.get("changelog", "")
                    )
                    self.session.openWithCallback(
                        self._confirmInstallUpdate,
                        MessageBox,
                        self._fmt(prompt),
                        MessageBox.TYPE_YESNO
                    )
                self._schedule_ui(prompt_update)
            except Exception:
                pass

        th = threading.Thread(target=worker)
        th.daemon = True
        th.start()

    def checkOnlineUpdate(self):
        prev_body = self["trans_body"].getText() if hasattr(self["trans_body"], "getText") else ""
        self["trans_body"].setText(self._fmt(t(self.ui_lang, "checking_update")))

        def worker():
            try:
                info = check_remote_version(self.cfg)
                def show_res():
                    self["trans_body"].setText(prev_body)
                    if info["has_update"]:
                        self.pending_ipk_url = info["ipk_url"]
                        prompt = "%s (v%s -> v%s)\n%s" % (
                            t(self.ui_lang, "update_available"),
                            info["current_version"],
                            info["remote_version"],
                            info.get("changelog", "")
                        )
                        self.session.openWithCallback(
                            self._confirmInstallUpdate,
                            MessageBox,
                            self._fmt(prompt),
                            MessageBox.TYPE_YESNO
                        )
                    else:
                        self.session.open(
                            MessageBox,
                            self._fmt("%s (v%s)" % (t(self.ui_lang, "up_to_date"), info["current_version"])),
                            MessageBox.TYPE_INFO,
                            timeout=5
                        )
                self._schedule_ui(show_res)
            except Exception as exc:
                err_txt = "Update check failed: %s" % str(exc)
                def show_err():
                    self["trans_body"].setText(prev_body)
                    self.session.open(MessageBox, err_txt, MessageBox.TYPE_ERROR, timeout=6)
                self._schedule_ui(show_err)

        th = threading.Thread(target=worker)
        th.daemon = True
        th.start()

    def _confirmInstallUpdate(self, confirmed):
        if not confirmed or not self.pending_ipk_url:
            return
        self["trans_body"].setText(self._fmt(t(self.ui_lang, "downloading_ipk")))

        def worker():
            try:
                download_and_install_ipk(self.pending_ipk_url, self.cfg)
                def ask_restart():
                    self.session.openWithCallback(
                        self._restartGui,
                        MessageBox,
                        self._fmt(t(self.ui_lang, "update_done")),
                        MessageBox.TYPE_YESNO
                    )
                self._schedule_ui(ask_restart)
            except Exception as exc:
                err_txt = "Install failed: %s" % str(exc)
                self._schedule_ui(lambda: self.session.open(MessageBox, err_txt, MessageBox.TYPE_ERROR, timeout=8))

        th = threading.Thread(target=worker)
        th.daemon = True
        th.start()

    def _restartGui(self, answer):
        if answer:
            self.session.open(TryQuitMainloop, 3)

    def showLiveBarAndClose(self):
        self._hid_native_infobar = False
        self.close()
        toggleTranslationBar(self.session)


def main(session, **kwargs):
    session.open(EpgTranslatorMain)


def toggleTranslationBar(session, **kwargs):
    global _AUTO_SERVICE
    if _AUTO_SERVICE is None:
        try:
            _AUTO_SERVICE = EpgAutoTranslatorService(session)
        except Exception:
            return
    _AUTO_SERVICE.toggleBannerNow()


def onSessionStart(reason, **kwargs):
    global _AUTO_SERVICE
    if reason == 0 and "session" in kwargs and _AUTO_SERVICE is None:
        try:
            _AUTO_SERVICE = EpgAutoTranslatorService(kwargs["session"])
        except Exception:
            pass


def Plugins(**kwargs):
    return [
        PluginDescriptor(
            name=PLUGIN_NAME,
            description="Auto & AI Full HD EPG Translator (Works with or without API keys)",
            where=PluginDescriptor.WHERE_SESSIONSTART,
            fnc=onSessionStart
        ),
        PluginDescriptor(
            name=PLUGIN_NAME,
            description="Full HD Auto & AI EPG Translator (Gemini, Groq, OpenAI, Free Mode)",
            where=[PluginDescriptor.WHERE_PLUGINMENU, PluginDescriptor.WHERE_EXTENSIONSMENU],
            icon="plugin.png",
            fnc=main
        ),
        PluginDescriptor(
            name="EPG Translation Bar (mizou1984)",
            description="Show or hide live EPG translation bar on demand",
            where=[PluginDescriptor.WHERE_EXTENSIONSMENU, PluginDescriptor.WHERE_EVENTINFO],
            icon="plugin.png",
            fnc=toggleTranslationBar
        ),
    ]
