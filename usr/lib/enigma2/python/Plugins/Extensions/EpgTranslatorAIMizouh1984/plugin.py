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
    from skin import loadSkin
except ImportError:
    try:
        from enigma import loadSkin
    except ImportError:
        def loadSkin(*args, **kwargs):
            pass

from . import PLUGIN_NAME, PLUGIN_VERSION
from .config_manager import load_config, save_config
from .languages import LANGUAGES, get_language_name, is_rtl_language
from .arabic_shaper import shape_rtl_text
from .ai_providers import PROVIDERS, translate_epg_event
from .updater import check_remote_version, download_and_install_ipk
from .locale import t

PLUGIN_DIR = os.path.dirname(__file__)
SKIN_FILE = os.path.join(PLUGIN_DIR, "skin_fhd.xml")
if os.path.exists(SKIN_FILE):
    try:
        loadSkin(SKIN_FILE)
    except Exception:
        pass


class EpgTranslatorSetup(ConfigListScreen, Screen):
    def __init__(self, session):
        Screen.__init__(self, session)
        self.cfg = load_config()
        self.ui_lang = self.cfg.get("ui_lang", "ar")
        self["setup_header"] = Label(self._fmt(t(self.ui_lang, "setup_title")))
        self["hint_label"] = Label(self._fmt(u"OK / Blue: VirtualKeyBoard for Gemini, Groq, OpenAI, DeepSeek API Keys"))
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
        return shape_rtl_text(text, enabled=self.cfg.get("arabic_reshaping", True))

    def _build_items(self):
        provider_choices = [(k, v["label"]) for k, v in PROVIDERS.items()]
        lang_choices = [(code, "%s (%s)" % (name_en, code)) for (code, name_en, _native, _rtl) in LANGUAGES]

        self.cfg_provider = ConfigSelection(default=self.cfg.get("provider", "gemini"), choices=provider_choices)
        self.cfg_model = ConfigText(default=str(self.cfg.get("model", "gemini-2.5-flash")), fixed_size=False)
        cur_key = self.cfg.get("api_keys", {}).get(self.cfg.get("provider", "gemini"), "")
        self.cfg_apikey = ConfigText(default=str(cur_key), fixed_size=False)
        self.cfg_custom_url = ConfigText(default=str(self.cfg.get("custom_endpoint", "")), fixed_size=False)
        self.cfg_target = ConfigSelection(default=self.cfg.get("target_lang", "ar"), choices=lang_choices)
        self.cfg_ui_lang = ConfigSelection(default=self.cfg.get("ui_lang", "ar"), choices=[("ar", "العربية (Arabic)"), ("en", "English")])
        self.cfg_arabic = ConfigYesNo(default=bool(self.cfg.get("arabic_reshaping", True)))
        self.cfg_autoupdate = ConfigYesNo(default=bool(self.cfg.get("auto_update_check", True)))
        self.cfg_cache = ConfigYesNo(default=bool(self.cfg.get("cache_enabled", True)))
        self.cfg_gh_owner = ConfigText(default=str(self.cfg.get("github_owner", "mizouh1984")), fixed_size=False)
        self.cfg_gh_repo = ConfigText(default=str(self.cfg.get("github_repo", "epg-translator-ai-mizouh1984")), fixed_size=False)

        self.list = [
            getConfigListEntry(self._fmt(t(self.ui_lang, "provider")), self.cfg_provider),
            getConfigListEntry(self._fmt(t(self.ui_lang, "model")), self.cfg_model),
            getConfigListEntry(self._fmt(t(self.ui_lang, "api_key")), self.cfg_apikey),
            getConfigListEntry(self._fmt(t(self.ui_lang, "custom_url")), self.cfg_custom_url),
            getConfigListEntry(self._fmt(t(self.ui_lang, "target_lang")), self.cfg_target),
            getConfigListEntry(self._fmt(t(self.ui_lang, "ui_lang")), self.cfg_ui_lang),
            getConfigListEntry(self._fmt(t(self.ui_lang, "arabic_shape")), self.cfg_arabic),
            getConfigListEntry(self._fmt(t(self.ui_lang, "auto_update")), self.cfg_autoupdate),
            getConfigListEntry(self._fmt(t(self.ui_lang, "cache_enabled")), self.cfg_cache),
            getConfigListEntry("GitHub Owner", self.cfg_gh_owner),
            getConfigListEntry("GitHub Repository", self.cfg_gh_repo),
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
        self.cfg["custom_endpoint"] = self.cfg_custom_url.value.strip()
        self.cfg["target_lang"] = self.cfg_target.value
        self.cfg["ui_lang"] = self.cfg_ui_lang.value
        self.cfg["arabic_reshaping"] = bool(self.cfg_arabic.value)
        self.cfg["auto_update_check"] = bool(self.cfg_autoupdate.value)
        self.cfg["cache_enabled"] = bool(self.cfg_cache.value)
        self.cfg["github_owner"] = self.cfg_gh_owner.value.strip()
        self.cfg["github_repo"] = self.cfg_gh_repo.value.strip()
        save_config(self.cfg)
        self.close(True)

    def keyCancel(self):
        self.close(False)


class EpgTranslatorMain(Screen):
    def __init__(self, session):
        Screen.__init__(self, session)
        self.cfg = load_config()
        self.ui_lang = self.cfg.get("ui_lang", "ar")
        self.current_event = {"channel": "", "time": "", "title": "", "short": "", "ext": ""}
        self.pending_ipk_url = ""

        self["header_title"] = Label("")
        self["version_label"] = Label("v%s | Full HD 1920x1080" % PLUGIN_VERSION)
        self["channel_name"] = Label("")
        self["event_time"] = Label("")
        self["provider_status"] = Label("")
        self["orig_header"] = Label("")
        self["orig_title"] = Label("")
        self["orig_short"] = Label("")
        self["orig_ext"] = Label("")
        self["trans_header"] = Label("")
        self["trans_title"] = Label("")
        self["trans_short"] = Label("")
        self["trans_ext"] = Label("")
        self["key_red"] = Label("")
        self["key_green"] = Label("")
        self["key_yellow"] = Label("")
        self["key_blue"] = Label("")

        self.ui_timer = eTimer()
        try:
            self.ui_timer_conn = self.ui_timer.timeout.connect(self._apply_pending_ui)
        except Exception:
            self.ui_timer.callback.append(self._apply_pending_ui)
        self._pending_ui_fn = None

        self["actions"] = ActionMap(["OkCancelActions", "ColorActions"], {
            "cancel": self.close,
            "red": self.close,
            "green": self.startTranslation,
            "ok": self.startTranslation,
            "yellow": self.checkOnlineUpdate,
            "blue": self.openSetup,
        }, -1)

        self.onLayoutFinish.append(self._initScreen)

    def _fmt(self, text, force_rtl=None):
        if force_rtl is None:
            force_rtl = is_rtl_language(self.cfg.get("target_lang", "ar")) or self.ui_lang == "ar"
        if force_rtl and self.cfg.get("arabic_reshaping", True):
            return shape_rtl_text(text, enabled=True)
        return text

    def _refreshLabels(self):
        self.cfg = load_config()
        self.ui_lang = self.cfg.get("ui_lang", "ar")
        self["header_title"].setText(self._fmt(t(self.ui_lang, "title"), force_rtl=(self.ui_lang == "ar")))
        self["orig_header"].setText(t(self.ui_lang, "original_epg"))
        self["trans_header"].setText(self._fmt(t(self.ui_lang, "translated_epg")))
        self["key_red"].setText(self._fmt(t(self.ui_lang, "btn_close")))
        self["key_green"].setText(self._fmt(t(self.ui_lang, "btn_translate")))
        self["key_yellow"].setText(self._fmt(t(self.ui_lang, "btn_update")))
        self["key_blue"].setText(self._fmt(t(self.ui_lang, "btn_setup")))
        prov = self.cfg.get("provider", "gemini").upper()
        lang_name = get_language_name(self.cfg.get("target_lang", "ar"))
        self["provider_status"].setText("AI: %s -> %s" % (prov, lang_name))

    def _initScreen(self):
        self._refreshLabels()
        self._loadCurrentChannelEpg()
        self.startTranslation()

    def _loadCurrentChannelEpg(self):
        service = self.session.nav.getCurrentService()
        ref = self.session.nav.getCurrentlyPlayingServiceReference()
        ch_name = "Live TV"
        if service:
            info = service.info()
            if info:
                ch_name = info.getName() or ch_name
        epg = eEPGCache.getInstance()
        title = ""
        short_desc = ""
        ext_desc = ""
        time_str = ""
        if epg and ref:
            event = epg.lookupEventTime(ref, -1, 0)
            if event:
                title = event.getEventName() or ""
                short_desc = event.getShortDescription() or ""
                ext_desc = event.getExtendedDescription() or ""
                begin = event.getBeginTime()
                dur = event.getDuration()
                if begin:
                    t1 = time.strftime("%H:%M", time.localtime(begin))
                    t2 = time.strftime("%H:%M", time.localtime(begin + dur))
                    time_str = "%s - %s" % (t1, t2)

        self.current_event = {
            "channel": ch_name,
            "time": time_str,
            "title": title,
            "short": short_desc,
            "ext": ext_desc,
        }
        self["channel_name"].setText(self._fmt(ch_name))
        self["event_time"].setText(time_str)
        if not title and not short_desc and not ext_desc:
            self["orig_title"].setText(t(self.ui_lang, "no_epg"))
            self["orig_short"].setText("")
            self["orig_ext"].setText("")
        else:
            self["orig_title"].setText(title)
            self["orig_short"].setText(short_desc)
            self["orig_ext"].setText(ext_desc)

    def _schedule_ui(self, fn):
        self._pending_ui_fn = fn
        self.ui_timer.start(50, True)

    def _apply_pending_ui(self):
        if self._pending_ui_fn:
            fn = self._pending_ui_fn
            self._pending_ui_fn = None
            fn()

    def startTranslation(self):
        if not self.current_event.get("title") and not self.current_event.get("ext"):
            return
        self["trans_title"].setText(self._fmt(t(self.ui_lang, "translating")))
        self["trans_short"].setText("")
        self["trans_ext"].setText("")

        def worker():
            try:
                res = translate_epg_event(
                    self.cfg,
                    self.current_event.get("title", ""),
                    self.current_event.get("short", ""),
                    self.current_event.get("ext", "")
                )
                def apply_ok():
                    self["trans_title"].setText(self._fmt(res.get("title", "")))
                    self["trans_short"].setText(self._fmt(res.get("short_desc", "")))
                    self["trans_ext"].setText(self._fmt(res.get("ext_desc", "")))
                self._schedule_ui(apply_ok)
            except Exception as exc:
                msg = str(exc)
                if "MISSING_API_KEY" in msg:
                    msg = t(self.ui_lang, "no_key")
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

    def checkOnlineUpdate(self):
        self["trans_title"].setText(self._fmt(t(self.ui_lang, "checking_update")))

        def worker():
            try:
                info = check_remote_version(self.cfg)
                def show_res():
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
                self._schedule_ui(lambda: self.session.open(MessageBox, err_txt, MessageBox.TYPE_ERROR, timeout=6))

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


def main(session, **kwargs):
    session.open(EpgTranslatorMain)


def Plugins(**kwargs):
    return [
        PluginDescriptor(
            name=PLUGIN_NAME,
            description="Full HD AI EPG Translator (Gemini, Groq, OpenAI) with Online OTA Updater",
            where=[PluginDescriptor.WHERE_PLUGINMENU, PluginDescriptor.WHERE_EXTENSIONSMENU],
            fnc=main
        ),
        PluginDescriptor(
            name=PLUGIN_NAME,
            description="Translate current Event EPG using AI",
            where=PluginDescriptor.WHERE_EVENTINFO,
            fnc=main
        ),
    ]
