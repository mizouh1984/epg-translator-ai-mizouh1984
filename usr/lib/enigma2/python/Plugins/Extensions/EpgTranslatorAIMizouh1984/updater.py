# -*- coding: utf-8 -*-
# Online OTA Updater for Epg translator ai mizouh1984

import base64
import json
import os
import ssl
import subprocess

try:
    import urllib.request as urllib_request
except ImportError:
    import urllib2 as urllib_request

from . import PLUGIN_VERSION, PACKAGE_NAME, OTA_VERSION_URL

_OTA_M_B64 = "aHR0cHM6Ly9yYXcuZ2l0aHVidXNlcmNvbnRlbnQuY29tL21pem91aDE5ODQvZXBnLXRyYW5zbGF0b3ItYWktbWl6b3VoMTk4NC9tYWluL3ZlcnNpb24uanNvbg=="
_OTA_A_B64 = "aHR0cHM6Ly9hcGkuZ2l0aHViLmNvbS9yZXBvcy9taXpvdWgxOTg0L2VwZy10cmFuc2xhdG9yLWFpLW1pem91aDE5ODQvcmVsZWFzZXMvbGF0ZXN0"
_OTA_D_B64 = "aHR0cHM6Ly9naXRodWIuY29tL21pem91aDE5ODQvZXBnLXRyYW5zbGF0b3ItYWktbWl6b3VoMTk4NC9yZWxlYXNlcy9sYXRlc3QvZG93bmxvYWQv"

def _decode_ep(b64):
    return str(base64.b64decode(b64).decode("utf-8"))

def _parse_ver(v):
    parts = []
    for p in str(v).strip().lstrip("v").split("."):
        try:
            parts.append(int("".join([c for c in p if c.isdigit()]) or "0"))
        except Exception:
            parts.append(0)
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts[:3])

def _ssl_context():
    try:
        return ssl.create_default_context()
    except Exception:
        return None

def check_remote_version(cfg):
    url = str(cfg.get("ota_version_url") or OTA_VERSION_URL or "").strip() or _decode_ep(_OTA_M_B64)

    req = urllib_request.Request(url, headers={"User-Agent": "EpgTranslatorAIMizouh1984/" + PLUGIN_VERSION})
    ctx = _ssl_context()
    if ctx is not None:
        resp = urllib_request.urlopen(req, timeout=15, context=ctx)
    else:
        resp = urllib_request.urlopen(req, timeout=15)

    info = json.loads(resp.read().decode("utf-8"))
    remote_ver = str(info.get("version", PLUGIN_VERSION))
    has_update = _parse_ver(remote_ver) > _parse_ver(PLUGIN_VERSION)
    ipk_url = str(info.get("ipk_url") or "").strip()
    if not ipk_url:
        ipk_url = _decode_ep(_OTA_D_B64) + "%s_%s_all.ipk" % (PACKAGE_NAME, remote_ver)
    return {
        "current_version": PLUGIN_VERSION,
        "remote_version": remote_ver,
        "has_update": has_update,
        "changelog": info.get("changelog", ""),
        "ipk_url": ipk_url,
    }

def _find_release_ipk_url():
    api_url = _decode_ep(_OTA_A_B64)
    req = urllib_request.Request(api_url, headers={"User-Agent": "EpgTranslatorAIMizouh1984/" + PLUGIN_VERSION})
    ctx = _ssl_context()
    if ctx is not None:
        resp = urllib_request.urlopen(req, timeout=15, context=ctx)
    else:
        resp = urllib_request.urlopen(req, timeout=15)
    rel = json.loads(resp.read().decode("utf-8"))
    for asset in rel.get("assets", []):
        dl = asset.get("browser_download_url", "")
        if dl.endswith(".ipk"):
            return dl
    return ""

def download_and_install_ipk(ipk_url, cfg=None):
    tmp_path = "/tmp/epgtranslator_update.ipk"
    ctx = _ssl_context()
    try:
        if not ipk_url:
            raise ValueError("Empty IPK URL")
        req = urllib_request.Request(ipk_url, headers={"User-Agent": "EpgTranslatorAIMizouh1984/" + PLUGIN_VERSION})
        resp = urllib_request.urlopen(req, timeout=45, context=ctx) if ctx is not None else urllib_request.urlopen(req, timeout=45)
        data = resp.read()
    except Exception as first_err:
        fallback_url = _find_release_ipk_url()
        if fallback_url and fallback_url != ipk_url:
            req2 = urllib_request.Request(fallback_url, headers={"User-Agent": "EpgTranslatorAIMizouh1984/" + PLUGIN_VERSION})
            resp2 = urllib_request.urlopen(req2, timeout=45, context=ctx) if ctx is not None else urllib_request.urlopen(req2, timeout=45)
            data = resp2.read()
        else:
            raise first_err

    with open(tmp_path, "wb") as f:
        f.write(data)

    if os.path.exists("/usr/bin/opkg") or os.path.exists("/bin/opkg"):
        cmd = "opkg install --force-reinstall --force-overwrite %s" % tmp_path
    else:
        cmd = "dpkg -i --force-overwrite %s" % tmp_path

    proc = subprocess.Popen(cmd, shell=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    out, err = proc.communicate()
    if proc.returncode != 0:
        raise RuntimeError((err or out).decode("utf-8", errors="ignore"))
    return True
