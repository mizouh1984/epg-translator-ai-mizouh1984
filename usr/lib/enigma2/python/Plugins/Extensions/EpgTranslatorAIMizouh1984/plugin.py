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
from Components.ConfigList import ConfigListScreen
from Components.config import ConfigSelection, ConfigText, ConfigYesNo, getConfigListEntry
from enigma import eEPGCache, eTimer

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
from .ai_providers import PROVIDERS, get_cached_translation, get_cache_stats, translate_epg_batch
from .updater import check_remote_version, download_and_install_ipk
from .locale import t

PLUGIN_DIR = os.path.dirname(__file__)
SKIN_FILE = os.path.join(PLUGIN_DIR, "skin_fhd.xml")
if loadSkin is not None and os.path.exists(SKIN_FILE):
    try:
        loadSkin(SKIN_FILE)
    except Exception:
        pass

_AUTO_SERVICE = None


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

    if epg and ref_str:
        try:
            now_ts = int(time.time())
            rows = epg.lookupEvent(["IBDETS", (ref_str, 0, now_ts, 720)])
            if rows and isinstance(rows, (list, tuple)):
                for row in rows:
                    if not row or len(row) < 6:
                        continue
                    _eid, begin_ts, dur, ev_title, ev_short, ev_ext = row[:6]
                    if not ev_title and not ev_short and not ev_ext:
                        continue
                    events.append({
                        "begin": begin_ts or 0,
                        "time": _fmt_ev_time(begin_ts or 0, dur or 0),
                        "title": ev_title or "",
                        "short": ev_short or "",
                        "ext": ev_ext or "",
                    })
                    if len(events) >= max_events:
                        break
        except Exception:
            events = []

    if not events and epg and ref:
        for offset in (0, 1):
            try:
                ev = epg.lookupEventTime(ref, -1, offset)
                if ev:
                    begin_ts = ev.getBeginTime() or 0
                    dur = ev.getDuration() or 0
                    ev_title = ev.getEventName() or ""
                    ev_short = ev.getShortDescription() or ""
                    ev_ext = ev.getExtendedDescription() or ""
                    if ev_title or ev_short or ev_ext:
                        events.append({
                            "begin": begin_ts,
                            "time": _fmt_ev_time(begin_ts, dur),
                            "title": ev_title,
                            "short": ev_short,
                            "ext": ev_ext,
                        })
            except Exception:
                pass

    cur_ev = events[0] if len(events) >= 1 else {"begin": 0, "time": "", "title": "", "short": "", "ext": ""}
    next_ev = events[1] if len(events) >= 2 else {"begin": 0, "time": "", "title": "", "short": "", "ext": ""}
    return {
        "ref": ref_str,
        "channel": ch_name,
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


class EpgTranslatorLiveBanner(Screen):
    skin = """<screen name="EpgTranslatorLiveBanner" position="100,664" size="1720,356" title="Live EPG Mini-Banner" flags="wfNoBorder" zPosition="10" backgroundColor="#0b111e">
    <eLabel position="0,0" size="1720,4" backgroundColor="#f59e0b" zPosition="1" />
    <eLabel position="0,4" size="1720,56" backgroundColor="#111a2e" zPosition="-1" />
    <widget name="banner_engine" position="28,12" size="760,40" font="Regular;22" halign="left" valign="center" foregroundColor="#10b981" transparent="1" />
    <widget name="banner_channel" position="800,12" size="892,40" font="Regular;26" halign="right" valign="center" foregroundColor="#f59e0b" transparent="1" />
    <eLabel position="0,60" size="1720,1" backgroundColor="#1e293b" zPosition="1" />
    <widget name="banner_now_tag" position="1440,72" size="248,42" font="Regular;24" halign="right" valign="center" foregroundColor="#fbbf24" transparent="1" />
    <widget name="banner_title" position="32,70" size="1396,48" font="Regular;32" halign="right" valign="center" foregroundColor="#ffffff" transparent="1" />
    <widget name="banner_desc" position="32,124" size="1656,144" font="Regular;24" halign="right" valign="top" foregroundColor="#e2e8f0" transparent="1" />
    <eLabel position="0,278" size="1720,1" backgroundColor="#1e293b" zPosition="1" />
    <eLabel position="0,279" size="1720,77" backgroundColor="#0f172a" zPosition="-1" />
    <widget name="banner_next_tag" position="1440,292" size="248,48" font="Regular;24" halign="right" valign="center" foregroundColor="#f59e0b" transparent="1" />
    <widget name="banner_next" position="32,292" size="1396,48" font="Regular;26" halign="right" valign="center" foregroundColor="#f8fafc" transparent="1" />
  </screen>"""

    def __init__(self, session):
        Screen.__init__(self, session)
        self["banner_engine"] = Label("")
        self["banner_channel"] = Label("")
        self["banner_now_tag"] = Label("")
        self["banner_title"] = Label("")
        self["banner_desc"] = Label("")
        self["banner_next_tag"] = Label("")
        self["banner_next"] = Label("")
        self.hide_timer = eTimer()
        try:
            self.hide_conn = self.hide_timer.timeout.connect(self.hideBanner)
        except Exception:
            self.hide_timer.callback.append(self.hideBanner)

    def showTranslated(self, cfg, channel, time_str, res, next_ev=None, next_res=None, duration_sec=8):
        ui_lang = cfg.get("ui_lang", "ar")
        lang_name = get_language_name(cfg.get("target_lang", "ar"))
        engine = res.get("engine", "Auto")
        cache_tag = " [SQLite 0ms]" if res.get("cached") else ""
        self["banner_engine"].setText("%s%s -> %s" % (engine, cache_tag, lang_name))
        ch_line = "%s  (%s)" % (channel, time_str) if time_str else channel
        self["banner_channel"].setText(_format_text(cfg, ch_line))
        self["banner_now_tag"].setText(_format_text(cfg, t(ui_lang, "now_playing"), force_rtl=(ui_lang == "ar")))
        self["banner_title"].setText(_format_text(cfg, res.get("title", "")))
        combined = []
        if res.get("short_desc"):
            combined.append(res["short_desc"])
        if res.get("ext_desc"):
            combined.append(res["ext_desc"])
        desc_text = u" — ".join(combined) if combined else ""
        self["banner_desc"].setText(_format_text(cfg, desc_text))

        self["banner_next_tag"].setText(_format_text(cfg, t(ui_lang, "next_event"), force_rtl=(ui_lang == "ar")))
        if next_res and next_res.get("title"):
            nt = next_res.get("title", "")
            n_time = (next_ev or {}).get("time", "")
            n_line = u"(%s) %s" % (n_time, nt) if n_time else nt
            self["banner_next"].setText(_format_text(cfg, n_line))
        else:
            self["banner_next"].setText(_format_text(cfg, u"—"))

        self.show()
        self.hide_timer.stop()
        if duration_sec > 0:
            self.hide_timer.start(int(duration_sec) * 1000, True)

    def hideBanner(self):
        self.hide_timer.stop()
        self.hide()


class EpgAutoTranslatorService(object):
    def __init__(self, session):
        self.session = session
        self.banner = None
        self.last_event_sig = ""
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

        try:
            if hasattr(session.nav, "event"):
                session.nav.event.append(self._on_nav_event)
        except Exception:
            pass

    def _on_nav_event(self, event):
        try:
            if iPlayableService is not None and event in (iPlayableService.evStart, iPlayableService.evUpdatedEventInfo):
                if self.banner is not None:
                    self.banner.hideBanner()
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

    def _can_show_banner(self):
        cur = getattr(self.session, "current_dialog", None)
        if cur is None:
            return True
        name = cur.__class__.__name__
        return name in ("InfoBar", "InfoBarSummary")

    def _on_zap_settled(self):
        cfg = load_config()
        if not cfg.get("auto_translate_on_zap", True):
            return
        batch_limit = max(5, min(10, int(cfg.get("batch_size", 8) or 8)))
        ev_pack = _read_upcoming_epg(self.session, max_events=batch_limit)
        events = ev_pack.get("events", [])
        if not events:
            return
        if bool(cfg.get("skip_same_lang", True)) and _is_already_target_language(
            cfg.get("target_lang", "ar"), ev_pack.get("title", ""), ev_pack.get("short", ""), ev_pack.get("ext", "")
        ):
            return
        sig = "%s|%s|%s" % (ev_pack.get("ref", ""), ev_pack.get("begin", 0), cfg.get("target_lang", "ar"))
        if sig == self.last_event_sig:
            return
        self.last_event_sig = sig

        def worker():
            try:
                results = translate_epg_batch(cfg, events)
                if not results:
                    return
                res_now = results[0]
                res_next = results[1] if len(results) > 1 else None
                ev_next = events[1] if len(events) > 1 else None
                duration = int(cfg.get("auto_banner_seconds", 8) or 0)
                if duration <= 0:
                    return
                def show_ui():
                    if not self._can_show_banner():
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
                            duration_sec=duration
                        )
                self._schedule_ui(show_ui)
            except Exception:
                pass

        th = threading.Thread(target=worker)
        th.daemon = True
        th.start()

    def toggleBannerNow(self):
        if self.banner is not None and getattr(self.banner, "shown", False):
            self.banner.hideBanner()
            return
        cfg = load_config()
        batch_limit = max(5, min(10, int(cfg.get("batch_size", 8) or 8)))
        ev_pack = _read_upcoming_epg(self.session, max_events=batch_limit)
        events = ev_pack.get("events", [])
        if not events:
            return
        duration = max(8, int(cfg.get("auto_banner_seconds", 8) or 8))

        cached_now = get_cached_translation(cfg, events[0].get("title", ""), events[0].get("short", ""), events[0].get("ext", ""))
        cached_next = None
        if len(events) > 1:
            cached_next = get_cached_translation(cfg, events[1].get("title", ""), events[1].get("short", ""), events[1].get("ext", ""))
        if cached_now and (len(events) == 1 or cached_next):
            banner = self._ensure_banner()
            if banner is not None:
                banner.showTranslated(
                    cfg,
                    ev_pack.get("channel", ""),
                    ev_pack.get("time", ""),
                    cached_now,
                    next_ev=(events[1] if len(events) > 1 else None),
                    next_res=cached_next,
                    duration_sec=duration
                )
            return

        def worker():
            try:
                results = translate_epg_batch(cfg, events)
                if not results:
                    return
                res_now = results[0]
                res_next = results[1] if len(results) > 1 else None
                ev_next = events[1] if len(events) > 1 else None
                def show_ui():
                    banner = self._ensure_banner()
                    if banner is not None:
                        banner.showTranslated(
                            cfg,
                            ev_pack.get("channel", ""),
                            ev_pack.get("time", ""),
                            res_now,
                            next_ev=ev_next,
                            next_res=res_next,
                            duration_sec=duration
                        )
                self._schedule_ui(show_ui)
            except Exception:
                pass

        th = threading.Thread(target=worker)
        th.daemon = True
        th.start()


class EpgTranslatorSetup(ConfigListScreen, Screen):
    skin = """<screen name="EpgTranslatorSetup" position="0,0" size="1920,1080" title="Epg translator ai mizouh1984 Setup" flags="wfNoBorder" backgroundColor="#0b111e">
    <eLabel position="0,0" size="1920,108" backgroundColor="#111a2e" zPosition="-1" />
    <eLabel position="0,108" size="1920,2" backgroundColor="#1e293b" zPosition="1" />
    <widget name="setup_header" position="60,22" size="1800,64" font="Regular;34" halign="right" valign="center" foregroundColor="#f59e0b" transparent="1" />

    <eLabel position="120,145" size="1680,775" backgroundColor="#111a2e" zPosition="-1" />
    <widget name="config" position="160,175" size="1600,640" itemHeight="52" font="Regular;26" scrollbarMode="showOnDemand" transparent="1" />
    <widget name="hint_label" position="160,830" size="1600,72" font="Regular;24" halign="right" valign="center" foregroundColor="#fbbf24" transparent="1" />

    <eLabel position="0,972" size="1920,108" backgroundColor="#0e1628" zPosition="-1" />
    <eLabel position="90,1004" size="26,38" backgroundColor="#ef4444" zPosition="1" />
    <widget name="key_red" position="130,1000" size="400,46" font="Regular;26" halign="right" valign="center" foregroundColor="#f8fafc" transparent="1" />
    <eLabel position="590,1004" size="26,38" backgroundColor="#10b981" zPosition="1" />
    <widget name="key_green" position="630,1000" size="400,46" font="Regular;26" halign="right" valign="center" foregroundColor="#f8fafc" transparent="1" />
    <eLabel position="1090,1004" size="26,38" backgroundColor="#3b82f6" zPosition="1" />
    <widget name="key_blue" position="1130,1000" size="500,46" font="Regular;26" halign="right" valign="center" foregroundColor="#f8fafc" transparent="1" />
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

        self.cfg_provider = ConfigSelection(default=self.cfg.get("provider", "gemini"), choices=provider_choices)
        self.cfg_model = ConfigText(default=str(self.cfg.get("model", "gemini-2.5-flash")), fixed_size=False)
        cur_key = self.cfg.get("api_keys", {}).get(self.cfg.get("provider", "gemini"), "")
        self.cfg_apikey = ConfigText(default=str(cur_key), fixed_size=False)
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
            getConfigListEntry(self._fmt(t(self.ui_lang, "zap_delay")), self.cfg_zap_delay),
            getConfigListEntry(self._fmt(t(self.ui_lang, "banner_sec")), self.cfg_banner_sec),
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
        self.cfg["provider"] = prov
        self.cfg["model"] = self.cfg_model.value.strip() or PROVIDERS[prov]["default_model"]
        self.cfg.setdefault("api_keys", {})[prov] = self.cfg_apikey.value.strip()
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
    <widget name="header_title" position="540,22" size="1320,64" font="Regular;34" halign="right" valign="center" foregroundColor="#f8fafc" transparent="1" />
    <widget name="version_label" position="60,28" size="460,52" font="Regular;22" halign="left" valign="center" foregroundColor="#f59e0b" transparent="1" />

    <!-- Channel & Status Bar -->
    <eLabel position="60,132" size="1800,102" backgroundColor="#131d33" zPosition="-1" />
    <eLabel position="60,132" size="1800,1" backgroundColor="#1e293b" zPosition="1" />
    <widget name="channel_name" position="960,144" size="870,44" font="Regular;32" halign="right" valign="center" foregroundColor="#f59e0b" transparent="1" />
    <widget name="event_time" position="960,192" size="870,32" font="Regular;22" halign="right" valign="center" foregroundColor="#94a3b8" transparent="1" />
    <widget name="provider_status" position="90,142" size="840,42" font="Regular;24" halign="left" valign="center" foregroundColor="#10b981" transparent="1" />
    <widget name="bar_hint" position="90,188" size="840,36" font="Regular;22" halign="left" valign="center" foregroundColor="#fbbf24" transparent="1" />

    <!-- Dual EPG Panels: Original (Left) & Auto/AI Translated (Right) -->
    <eLabel position="60,256" size="880,620" backgroundColor="#111a2e" zPosition="-1" />
    <eLabel position="980,256" size="880,620" backgroundColor="#111a2e" zPosition="-1" />
    <eLabel position="60,320" size="880,1" backgroundColor="#1e293b" zPosition="1" />
    <eLabel position="980,320" size="880,1" backgroundColor="#1e293b" zPosition="1" />

    <widget name="orig_header" position="88,266" size="824,46" font="Regular;26" halign="left" valign="center" foregroundColor="#94a3b8" transparent="1" />
    <widget name="orig_title" position="88,338" size="824,84" font="Regular;30" halign="left" valign="top" foregroundColor="#e2e8f0" transparent="1" />
    <widget name="orig_short" position="88,428" size="824,68" font="Regular;24" halign="left" valign="top" foregroundColor="#94a3b8" transparent="1" />
    <widget name="orig_ext" position="88,506" size="824,352" font="Regular;26" halign="left" valign="top" foregroundColor="#cbd5e1" transparent="1" />

    <widget name="trans_header" position="1008,266" size="824,46" font="Regular;26" halign="right" valign="center" foregroundColor="#f59e0b" transparent="1" />
    <widget name="trans_title" position="1008,338" size="824,84" font="Regular;32" halign="right" valign="top" foregroundColor="#ffffff" transparent="1" />
    <widget name="trans_short" position="1008,428" size="824,68" font="Regular;24" halign="right" valign="top" foregroundColor="#fbbf24" transparent="1" />
    <widget name="trans_ext" position="1008,506" size="824,352" font="Regular;28" halign="right" valign="top" foregroundColor="#f1f5f9" transparent="1" />

    <!-- Next Program Batch Strip -->
    <eLabel position="60,890" size="1800,66" backgroundColor="#131d33" zPosition="-1" />
    <eLabel position="60,890" size="1800,1" backgroundColor="#1e293b" zPosition="1" />
    <widget name="next_header" position="1520,899" size="312,48" font="Regular;24" halign="right" valign="center" foregroundColor="#f59e0b" transparent="1" />
    <widget name="next_title" position="88,899" size="1420,48" font="Regular;26" halign="right" valign="center" foregroundColor="#e2e8f0" transparent="1" />

    <!-- Bottom Remote Key Bar (Red / Green / Yellow / Blue) -->
    <eLabel position="0,972" size="1920,108" backgroundColor="#0e1628" zPosition="-1" />
    <eLabel position="0,972" size="1920,2" backgroundColor="#1e293b" zPosition="1" />

    <eLabel position="90,1004" size="26,38" backgroundColor="#ef4444" zPosition="1" />
    <widget name="key_red" position="130,1000" size="340,46" font="Regular;26" halign="right" valign="center" foregroundColor="#f8fafc" transparent="1" />

    <eLabel position="530,1004" size="26,38" backgroundColor="#10b981" zPosition="1" />
    <widget name="key_green" position="570,1000" size="360,46" font="Regular;26" halign="right" valign="center" foregroundColor="#f8fafc" transparent="1" />

    <eLabel position="990,1004" size="26,38" backgroundColor="#eab308" zPosition="1" />
    <widget name="key_yellow" position="1030,1000" size="360,46" font="Regular;26" halign="right" valign="center" foregroundColor="#f8fafc" transparent="1" />

    <eLabel position="1450,1004" size="26,38" backgroundColor="#3b82f6" zPosition="1" />
    <widget name="key_blue" position="1490,1000" size="370,46" font="Regular;26" halign="right" valign="center" foregroundColor="#f8fafc" transparent="1" />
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
        self["orig_title"] = Label("")
        self["orig_short"] = Label("")
        self["orig_ext"] = Label("")
        self["trans_header"] = Label("")
        self["trans_title"] = Label("")
        self["trans_short"] = Label("")
        self["trans_ext"] = Label("")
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

        self["actions"] = ActionMap(["OkCancelActions", "ColorActions", "NumberActions", "EPGSelectActions"], {
            "cancel": self.close,
            "red": self.close,
            "green": self.startTranslation,
            "ok": self.startTranslation,
            "yellow": self.checkOnlineUpdate,
            "blue": self.openSetup,
            "0": self.showLiveBarAndClose,
            "info": self.showLiveBarAndClose,
        }, -1)

        self.onLayoutFinish.append(self._initScreen)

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
        self["provider_status"].setText("%s -> %s  [SQLite:%d]" % (mode_label, lang_name, cnt))

    def _initScreen(self):
        self._refreshLabels()
        self._loadCurrentChannelEpg()
        events = self.current_event.get("events", [])
        cached_now = get_cached_translation(
            self.cfg,
            self.current_event.get("title", ""),
            self.current_event.get("short", ""),
            self.current_event.get("ext", "")
        )
        if cached_now:
            self["trans_title"].setText(self._fmt(cached_now.get("title", "")))
            self["trans_short"].setText(self._fmt(cached_now.get("short_desc", "")))
            self["trans_ext"].setText(self._fmt(cached_now.get("ext_desc", "")))
            if len(events) > 1:
                cached_next = get_cached_translation(
                    self.cfg,
                    events[1].get("title", ""),
                    events[1].get("short", ""),
                    events[1].get("ext", "")
                )
                if cached_next:
                    n_time = events[1].get("time", "")
                    nt = cached_next.get("title", "")
                    self["next_title"].setText(self._fmt(u"(%s) %s" % (n_time, nt) if n_time else nt))
                else:
                    self.startTranslation(silent_header=True)
        else:
            self.startTranslation()

        if bool(self.cfg.get("auto_update_check", True)) and not self._auto_update_checked:
            self._auto_update_checked = True
            self._checkUpdateSilentlyOnOpen()

    def _loadCurrentChannelEpg(self):
        batch_limit = max(5, min(10, int(self.cfg.get("batch_size", 8) or 8)))
        ev = _read_upcoming_epg(self.session, max_events=batch_limit)
        self.current_event = ev
        self["channel_name"].setText(self._fmt(ev["channel"]))
        self["event_time"].setText(ev["time"])
        if not ev["title"] and not ev["short"] and not ev["ext"]:
            self["orig_title"].setText(t(self.ui_lang, "no_epg"))
            self["orig_short"].setText("")
            self["orig_ext"].setText("")
            self["next_title"].setText("")
        else:
            self["orig_title"].setText(ev["title"])
            self["orig_short"].setText(ev["short"])
            self["orig_ext"].setText(ev["ext"])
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
            self["trans_title"].setText(self._fmt(t(self.ui_lang, "translating")))
            self["trans_short"].setText("")
            self["trans_ext"].setText("")

        def worker():
            try:
                results = translate_epg_batch(self.cfg, events)
                res_now = results[0] if results else {}
                res_next = results[1] if len(results) > 1 else None
                ev_next = events[1] if len(events) > 1 else None
                def apply_ok():
                    self["trans_title"].setText(self._fmt(res_now.get("title", "")))
                    self["trans_short"].setText(self._fmt(res_now.get("short_desc", "")))
                    self["trans_ext"].setText(self._fmt(res_now.get("ext_desc", "")))
                    if res_next and res_next.get("title"):
                        n_time = (ev_next or {}).get("time", "")
                        nt = res_next.get("title", "")
                        self["next_title"].setText(self._fmt(u"(%s) %s" % (n_time, nt) if n_time else nt))
                self._schedule_ui(apply_ok)
            except Exception as exc:
                msg = str(exc)
                if not silent_header:
                    def apply_err():
                        self["trans_title"].setText(self._fmt(msg))
                    self._schedule_ui(apply_err)

        th = threading.Thread(target=worker)
        th.daemon = True
        th.start()

    def openSetup(self):
        self.session.openWithCallback(self._onSetupClosed, EpgTranslatorSetup)

    def _onSetupClosed(self, saved):
        self._refreshLabels()
        if saved:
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
        prev_title = self["trans_title"].getText() if hasattr(self["trans_title"], "getText") else ""
        self["trans_title"].setText(self._fmt(t(self.ui_lang, "checking_update")))

        def worker():
            try:
                info = check_remote_version(self.cfg)
                def show_res():
                    self["trans_title"].setText(prev_title)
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
                    self["trans_title"].setText(prev_title)
                    self.session.open(MessageBox, err_txt, MessageBox.TYPE_ERROR, timeout=6)
                self._schedule_ui(show_err)

        th = threading.Thread(target=worker)
        th.daemon = True
        th.start()

    def _confirmInstallUpdate(self, confirmed):
        if not confirmed or not self.pending_ipk_url:
            return
        self["trans_title"].setText(self._fmt(t(self.ui_lang, "downloading_ipk")))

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
