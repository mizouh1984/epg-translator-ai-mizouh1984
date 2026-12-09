# -*- coding: utf-8 -*-
# Online OTA Updater via GitHub version.json for Epg translator ai mizouh1984

import json
import os
import ssl
import subprocess

try:
    import urllib.request as urllib_request
except ImportError:
    import urllib2 as urllib_request

from . import PLUGIN_VERSION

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
    owner = cfg.get("github_owner", "mizouh1984")
    repo = cfg.get("github_repo", "epg-translator-ai-mizouh1984")
    branch = cfg.get("github_branch", "main")
    url = "https://raw.githubusercontent.com/%s/%s/%s/version.json" % (owner, repo, branch)

    req = urllib_request.Request(url, headers={"User-Agent": "EpgTranslatorAIMizouh1984/" + PLUGIN_VERSION})
    ctx = _ssl_context()
    if ctx is not None:
        resp = urllib_request.urlopen(req, timeout=15, context=ctx)
    else:
        resp = urllib_request.urlopen(req, timeout=15)

    info = json.loads(resp.read().decode("utf-8"))
    remote_ver = str(info.get("version", PLUGIN_VERSION))
    has_update = _parse_ver(remote_ver) > _parse_ver(PLUGIN_VERSION)
    return {
        "current_version": PLUGIN_VERSION,
        "remote_version": remote_ver,
        "has_update": has_update,
        "changelog": info.get("changelog", ""),
        "ipk_url": info.get("ipk_url", ""),
    }

def download_and_install_ipk(ipk_url):
    if not ipk_url:
        raise ValueError("Empty IPK URL in version.json")
    tmp_path = "/tmp/epgtranslator_update.ipk"
    req = urllib_request.Request(ipk_url, headers={"User-Agent": "EpgTranslatorAIMizouh1984/" + PLUGIN_VERSION})
    ctx = _ssl_context()
    if ctx is not None:
        resp = urllib_request.urlopen(req, timeout=45, context=ctx)
    else:
        resp = urllib_request.urlopen(req, timeout=45)
    with open(tmp_path, "wb") as f:
        f.write(resp.read())

    if os.path.exists("/usr/bin/opkg") or os.path.exists("/bin/opkg"):
        cmd = "opkg install --force-overwrite %s" % tmp_path
    else:
        cmd = "dpkg -i --force-overwrite %s" % tmp_path

    proc = subprocess.Popen(cmd, shell=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    out, err = proc.communicate()
    if proc.returncode != 0:
        raise RuntimeError((err or out).decode("utf-8", errors="ignore"))
    return True
