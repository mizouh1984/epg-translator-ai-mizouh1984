# -*- coding: utf-8 -*-
# Online OTA Updater via GitHub Releases API & version.json for Epg translator ai mizouh1984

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
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        return ctx
    except Exception:
        return None


def _http_get_json(url, timeout=15):
    req = urllib_request.Request(
        url,
        headers={
            "User-Agent": "EpgTranslatorAIMizouh1984/" + PLUGIN_VERSION,
            "Accept": "application/vnd.github+json",
        },
    )
    ctx = _ssl_context()
    if ctx is not None:
        resp = urllib_request.urlopen(req, timeout=timeout, context=ctx)
    else:
        resp = urllib_request.urlopen(req, timeout=timeout)
    return json.loads(resp.read().decode("utf-8"))


def _is_deb_system():
    return os.path.exists("/usr/bin/dpkg") and not os.path.exists("/usr/bin/opkg")


def _find_release_info(owner, repo):
    api_url = "https://api.github.com/repos/%s/%s/releases/latest" % (owner, repo)
    rel = _http_get_json(api_url, timeout=15)
    tag = str(rel.get("tag_name", PLUGIN_VERSION)).lstrip("v")
    changelog = rel.get("body", "") or ""
    want_ext = ".deb" if _is_deb_system() else ".ipk"
    pkg_url = ""
    fallback_ipk = ""
    for asset in rel.get("assets", []):
        dl = asset.get("browser_download_url", "")
        if dl.endswith(want_ext):
            pkg_url = dl
            break
        if dl.endswith(".ipk"):
            fallback_ipk = dl
    return tag, (pkg_url or fallback_ipk), changelog


def check_remote_version(cfg):
    owner = (cfg.get("github_owner") or "mizouh1984").strip()
    repo = (cfg.get("github_repo") or "epg-translator-ai-mizouh1984").strip()
    branch = (cfg.get("github_branch") or "main").strip()

    # 1. جلب بيانات الإصدار الفعلي مباشرة من GitHub Releases API (الأدق والأضمن)
    try:
        remote_ver, pkg_url, changelog = _find_release_info(owner, repo)
        if remote_ver and pkg_url:
            has_update = _parse_ver(remote_ver) > _parse_ver(PLUGIN_VERSION)
            return {
                "current_version": PLUGIN_VERSION,
                "remote_version": remote_ver,
                "has_update": has_update,
                "changelog": changelog,
                "ipk_url": pkg_url,
            }
    except Exception:
        pass

    # 2. خيار احتياطي عبر version.json
    url = "https://raw.githubusercontent.com/%s/%s/%s/version.json" % (owner, repo, branch)
    info = _http_get_json(url, timeout=15)
    remote_ver = str(info.get("version", PLUGIN_VERSION)).lstrip("v")
    has_update = _parse_ver(remote_ver) > _parse_ver(PLUGIN_VERSION)
    return {
        "current_version": PLUGIN_VERSION,
        "remote_version": remote_ver,
        "has_update": has_update,
        "changelog": info.get("changelog", ""),
        "ipk_url": info.get("ipk_url", ""),
    }


def download_and_install_ipk(ipk_url, cfg=None):
    owner = ((cfg or {}).get("github_owner") or "mizouh1984").strip()
    repo = ((cfg or {}).get("github_repo") or "epg-translator-ai-mizouh1984").strip()

    # تحديث الرابط من GitHub Releases مباشرة لتجنب أي رابط قديم أو مكسور
    live_url = ""
    try:
        _, live_url, _ = _find_release_info(owner, repo)
    except Exception:
        live_url = ""

    target_url = live_url or ipk_url
    if not target_url:
        raise ValueError("No downloadable package (.ipk/.deb) found in GitHub Releases")

    is_deb = target_url.endswith(".deb") or _is_deb_system()
    tmp_path = "/tmp/epgtranslator_update.deb" if is_deb else "/tmp/epgtranslator_update.ipk"

    req = urllib_request.Request(
        target_url,
        headers={"User-Agent": "EpgTranslatorAIMizouh1984/" + PLUGIN_VERSION},
    )
    ctx = _ssl_context()
    resp = urllib_request.urlopen(req, timeout=45, context=ctx) if ctx is not None else urllib_request.urlopen(req, timeout=45)
    data = resp.read()

    if not data or len(data) < 512:
        raise RuntimeError("Downloaded package is empty or invalid")

    with open(tmp_path, "wb") as f:
        f.write(data)

    if is_deb:
        cmd = "dpkg -i --force-overwrite %s" % tmp_path
    else:
        cmd = "opkg install --force-reinstall --force-overwrite %s" % tmp_path

    proc = subprocess.Popen(cmd, shell=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    out, err = proc.communicate()
    try:
        os.remove(tmp_path)
    except Exception:
        pass
    if proc.returncode != 0:
        raise RuntimeError((err or out).decode("utf-8", errors="ignore"))
    return True
