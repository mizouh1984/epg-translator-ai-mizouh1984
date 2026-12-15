# -*- coding: utf-8 -*-
# MizouPosterPixmap Renderer for third-party Enigma2 skins
# Renders poster image path emitted by MizouPoster Converter via native ePicLoad

import os
from Components.Renderer.Renderer import Renderer
from enigma import ePixmap, ePicLoad


class MizouPosterPixmap(Renderer):
    def __init__(self):
        Renderer.__init__(self)
        self.picload = None
        self.picload_conn = None
        self._last_path = ""
        self._pending_path = ""

    GUI_WIDGET = ePixmap

    def _clear_pixmap(self):
        if self.instance is not None:
            try:
                self.instance.setPixmap(None)
                self.instance.hide()
            except Exception:
                pass

    def _on_pic_decoded(self, picInfo=None):
        if not self.instance or not self.picload:
            return
        try:
            ptr = self.picload.getData()
            if ptr is not None:
                self.instance.setPixmap(ptr)
                self.instance.show()
            else:
                self._clear_pixmap()
        except Exception:
            self._clear_pixmap()

    def _load_file(self, path):
        if not self.instance:
            return
        if not path or not os.path.exists(path):
            self._last_path = ""
            self._clear_pixmap()
            return
        if path == self._last_path:
            try:
                self.instance.show()
            except Exception:
                pass
            return
        try:
            sz = self.instance.size()
            w = max(60, int(sz.width())) if sz else 220
            h = max(90, int(sz.height())) if sz else 330
            if self.picload is None:
                self.picload = ePicLoad()
                try:
                    self.picload_conn = self.picload.PictureData.connect(self._on_pic_decoded)
                except Exception:
                    self.picload.PictureData.get().append(self._on_pic_decoded)
            self.picload.setPara([w, h, 1, 1, False, 1, "#00000000"])
            self._last_path = path
            self.picload.startDecode(path)
        except Exception:
            try:
                self.instance.setPixmapFromFile(path)
                self.instance.show()
                self._last_path = path
            except Exception:
                self._clear_pixmap()

    def changed(self, what):
        if what[0] == self.CHANGED_CLEAR:
            self._last_path = ""
            self._clear_pixmap()
            return
        if self.instance is not None:
            path = str(getattr(self.source, "text", "") or "").strip()
            self._load_file(path)

    def onShow(self):
        if self.instance is not None:
            path = str(getattr(self.source, "text", "") or "").strip()
            if path:
                self._load_file(path)
