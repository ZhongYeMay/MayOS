#!/usr/bin/env python3
"""Validate MayOS website navigation, download links, version and MP4 integrity."""
from html.parser import HTMLParser
from pathlib import Path
import hashlib
import json
import os
import re
import struct
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent
CURRENT = "0.5.1-pre1"  # historical release regression checks
OFFICIAL = "0.5.2"  # historical dual-kernel channel
LINUX_STABLE = "0.5.4"
OFFICIAL_ISO = "MayOS-0.5.2-DualKernel-Live-Installer-x86_64.iso"
MULTILINGUAL = "0.5.2-pre1"
CJK_PREVIEW = "0.5.2-pre2"
HARDWARE_PREVIEW = "0.5.2-pre3"
POINTER_PREVIEW = "0.5.2-pre4"
HISTORIC_DEMOS = "0.4.1-pre2"
DEMO_RELEASE = "0.4.0-pre3"
PREFIX = "MayOS-0.4.0-pre3-all-features-"


class SiteParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.title = False
        self.lang = None
        self.ids = set()
        self.urls = []
        self.images_without_alt = []
        self.videos = 0
        self.nav_links = []
        self.selected = []
        self.in_main_nav = False
        self.has_footer = False

    def handle_endtag(self, tag):
        if tag == "nav":
            self.in_main_nav = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "html":
            self.lang = attrs.get("lang")
        if tag == "nav":
            self.in_main_nav = attrs.get("id") == "nav"
        if tag == "a" and self.in_main_nav:
            self.nav_links.append(attrs["href"])
            if attrs.get("aria-current") == "page":
                self.selected.append(attrs["href"])
        if tag == "footer":
            self.has_footer = True
        if tag == "source" and attrs.get("srcset"):
            self.urls.extend(item.strip().split()[0] for item in attrs["srcset"].split(","))
        if tag == "video" and attrs.get("poster"):
            self.urls.append(attrs["poster"])
        if tag == "title":
            self.title = True
        if attrs.get("id"):
            assert attrs["id"] not in self.ids, ("duplicate id", attrs["id"])
            self.ids.add(attrs["id"])
        if tag in {"a", "source", "img", "script", "link"}:
            url = attrs.get("href") or attrs.get("src")
            if url:
                self.urls.append(url)
        if tag == "img" and not attrs.get("alt"):
            self.images_without_alt.append(attrs.get("src"))
        if tag == "video":
            self.videos += 1
            assert "controls" in attrs, "Video player must be interactive"


docs = {}
for page in ROOT.glob("*.html"):
    parsed = SiteParser()
    source = page.read_text(encoding="utf-8")
    parsed.feed(source)
    assert parsed.lang == "zh-CN" and parsed.title, page.name
    assert not parsed.images_without_alt, (page.name, parsed.images_without_alt)
    assert 'href="#"' not in source and "href='#'" not in source
    assert "javascript:" not in source.lower()
    docs[page.name] = (parsed, source)

routes = {
    "index.html", "demos.html", "download.html", "requirements.html",
    "deployment.html", "linux64-installed.html", "linux64-screenshots.html", "changelog.html",
}
assert routes <= set(docs)
for page in routes:
    parsed, _ = docs[page]
    assert set(parsed.nav_links) == routes, (page, "incomplete navigation")
    assert parsed.selected == [page] and parsed.has_footer, (page, "shared layout")
    assert {"nav", "menu", "theme", "main"} <= parsed.ids, (page, "navigation controls")
for asset in re.findall(r'url\("([^"]+)"\)', (ROOT / "style.css").read_text(encoding="utf-8")):
    assert (ROOT / asset).is_file(), ("missing stylesheet asset", asset)
print("PASS: all eight public routes, active links, shared controls and local assets")
assert 'href="deployment.html"' in docs["download.html"][1]
assert 'id="latest-dual-installer"' in docs["download.html"][1]
assert f'/releases/download/v{OFFICIAL}/{OFFICIAL_ISO}' in docs['download.html'][1]
assert f'/releases/download/v{OFFICIAL}/{OFFICIAL_ISO}' in docs['deployment.html'][1]
assert OFFICIAL_ISO in docs['deployment.html'][1]
assert 'download.html#latest-dual-installer' in docs['index.html'][1]
assert "MayOS Live 0.5.2" in docs["deployment.html"][1]
assert 'id="linux-persistence-054"' in docs["requirements.html"][1]
assert '0.5.4-dev' in docs["requirements.html"][1]
assert '44991291384' in docs["requirements.html"][1]
assert '不包含在正式版 0.5.2 ISO' in docs["requirements.html"][1]
assert "安装版本" in docs["deployment.html"][1] or "安装" in docs["deployment.html"][1]
assert "QEMU" in docs["deployment.html"][1]
assert "Secure Boot" in docs["deployment.html"][1]

for key in ("x86_64", "512 MiB", "80 MiB", "96 MiB", "Secure Boot", "0.5.2", "UEFI x64", "Live"):
    assert key in docs["requirements.html"][1], ("hardware requirements missing", key)
for page in ("index.html", "download.html"):
    assert 'href="requirements.html"' in docs[page][1], ("missing hardware navigation", page)
for name in ("index.html", "download.html"):
    assert CURRENT in docs[name][1], (name, "stale release")
    assert "0.3.0-pre2" not in docs[name][1], name
home = docs["index.html"][1]
linux_iso = f"MayOS-{LINUX_STABLE}-Linux64-Offline-Installer-x86_64.iso"
linux_url = f"https://github.com/ZhongYeMay/MayOS/releases/download/v{LINUX_STABLE}/{linux_iso}"
linux_notes = f"https://github.com/ZhongYeMay/MayOS/releases/tag/v{LINUX_STABLE}"
download = docs["download.html"][1]
# The R1 install release is independent of the unchanged historical update catalog.
r1_tag = "v0.5.4%2Besd.1"
r1_iso = "MayOS-B6.iso"
r1_url = f"https://github.com/ZhongYeMay/MayOS/releases/download/{r1_tag}/{r1_iso}"
r1_notes = f"https://github.com/ZhongYeMay/MayOS/releases/tag/{r1_tag}"
r1_digest = "ebc13a12b135afe0834462569615888e19d10556a33303d62cad75be780706cf"
r1_run = "https://github.com/ZhongYeMay/MayOS/actions/runs/51967604827"
assert f'id="primary-iso" href="{r1_url}"' in home
assert 'href="requirements.html#linux64-stable"' in home
for page in ("index.html", "download.html", "linux64-installed.html"):
    links = docs[page][0].urls
    assert r1_url in links and r1_url + ".sha256" in links, (page, "R1 ISO or checksum missing")
    assert "383.23 MiB" in docs[page][1]
    if page != "index.html":
        assert linux_url in links and linux_url + ".sha256" in links, (page, "historical Linux64 ISO or checksum missing")
assert r1_notes in docs["download.html"][0].urls
assert f'id="linux64-stable-digest">{r1_digest}</code>' in download
assert f"sha256sum -c {r1_iso}.sha256" in docs["linux64-installed.html"][1]
for page in ("index.html", "download.html", "linux64-installed.html", "requirements.html"):
    assert r1_run in docs[page][0].urls
    assert "3 GiB" in docs[page][1] and "32 GiB" in docs[page][1]
assert 'id="linux64-original-stable"' in download
for page in ("changelog.html", "download.html", "requirements.html", "linux64-screenshots.html"):
    assert "linux64-stable" in docs[page][0].ids
assert linux_notes in docs["changelog.html"][0].urls and linux_notes in docs["download.html"][0].urls
for shot in ("desktop", "appearance", "confirm", "clock"):
    path = f"media/linux64-054-{shot}-1080p.png"
    assert path in docs["index.html"][0].urls and path in docs["linux64-screenshots.html"][0].urls
    header = (ROOT / path).read_bytes()[:24]
    assert header[:8] == bytes.fromhex("89504e470d0a1a0a"), (shot, "not a PNG")
    assert struct.unpack(">II", header[16:24]) == (1920, 1080), (shot, "not 1080p")
assert download.index('id="linux64-stable"') < download.index('id="linux64-low-memory-installed"')
beta6_iso = "MayOS-0.5.4-beta.6-Linux64-Offline-Installer-x86_64.iso"
assert f'/releases/download/v0.5.4-beta.6/{beta6_iso}.sha256' in download
assert "b95b4accf1504863e329db6c2813d555af4b0c628402d92f43fa014aa58b9a08" in download
assert "media/linux64-beta6-desktop-1080p.png" in docs["linux64-screenshots.html"][0].urls
assert "linux64-beta6" in docs["requirements.html"][0].ids
for detail in ("512 MiB", "256 MiB", "128 MiB", "64 MiB", "5 GiB", "512 字节", "47528401086"):
    assert detail in docs["requirements.html"][1]
assert "0.4.1-pre2" in docs["download.html"][1], "historic release download not retained"
assert f'/releases/tag/v{OFFICIAL}' in docs["changelog.html"][1], "official notes missing"
assert 'href="requirements.html#live"' in docs["index.html"][1], "Live requirements link missing"
assert 'id="live"' in docs["requirements.html"][1], "Live section missing"
assert 'a394e27c608e09d5dd1848b288cf540541319841b022e9da60448e3a2a4bba91' in docs["download.html"][1], "published official SHA missing"

assert f"MayOS-{CURRENT}-Installer-x86_64.iso" in docs["download.html"][1]
assert f"/download/v{CURRENT}/SHA256SUMS.txt" in docs["download.html"][1]
assert "installer-preview" in docs["demos.html"][0].ids
assert "multilingual-preview" in docs["changelog.html"][0].ids
assert "multilingual" in docs["demos.html"][0].ids
assert "cjk-input" in docs["demos.html"][0].ids
assert "cjk-installer" in docs["download.html"][0].ids
assert "hardware-preview" in docs["requirements.html"][0].ids
assert "modern-hardware" in docs["demos.html"][0].ids
assert "pointer-preview" in docs["download.html"][0].ids
assert "windows-pointers" in docs["demos.html"][0].ids
assert f"/releases/tag/v{MULTILINGUAL}" in docs["download.html"][1]
assert f"/releases/tag/v{CURRENT}" in docs["index.html"][1]
assert HISTORIC_DEMOS in docs["demos.html"][1], "historic QEMU demo missing"

pending = []
for name, (doc, _) in docs.items():
    for url in doc.urls:
        if url.startswith(("http://", "https://", "data:", "mailto:")):
            continue
        path, sep, anchor = url.partition("#")
        if path.startswith("//"):
            continue
        target = ROOT / path if path else ROOT / name
        if path and not target.is_file():
            if path.startswith("media/" + PREFIX) and path.endswith((".mp4", ".json")):
                pending.append(str(target.relative_to(ROOT)))
                continue
            raise AssertionError(("broken link", name, url))
        if anchor and path.endswith(".html") or (anchor and not path):
            dest_doc = docs.get(path or name)
            assert dest_doc and anchor in dest_doc[0].ids, ("broken anchor", name, url)

assert docs["demos.html"][0].videos == 3
assert "MayOS-0.4.1-pre2-dual-boot-x86_64.iso" in docs["download.html"][1]
assert "MayOS-0.4.1-pre2-MayKernel-x86_64.iso" in docs["download.html"][1]
assert "v0.4.0-pre1" in docs["download.html"][1], "historic pre1 download omitted"

if not pending:
    for kernel in ("MayKernel", "Linux"):
        stem = PREFIX + kernel
        mp4 = ROOT / "media" / (stem + ".mp4")
        metadata = ROOT / "media" / (stem + ".json")
        assert mp4.stat().st_size > 10_000
        record = json.loads(metadata.read_text(encoding="utf-8"))
        assert record["mayos_release"] == DEMO_RELEASE
        assert record["video"] == mp4.name
        assert record["kernel"] == ("custom" if kernel == "MayKernel" else "linux")
        assert record["frames"] >= 180 and record["duration_seconds"] >= 18
        assert hashlib.sha256(mp4.read_bytes()).hexdigest() == record["video_sha256"]
    print("PASS: MayOS 0.4.1-pre2 website and archived pre3 media hashes")
elif os.environ.get("REQUIRE_PRE2_RECORDINGS") == "1":
    raise AssertionError(("Missing verified pre2 boot media", pending))
else:
    print("PASS: website and Release links; video publication pending:", pending)

for asset in ("MayOS-0.4.1-pre2-MayKernel64-All-Functions.mp4",
              "MayOS-0.4.1-pre2-Linux64-All-Functions.mp4",
              "MayOS-0.4.1-pre2-desktop.png"):
    assert asset in (docs["demos.html"][1] + docs["index.html"][1]), asset

# Changelog page is navigable from every existing page, including prereleases.
assert "changelog.html" in docs
for name in ("index.html", "download.html", "demos.html"):
    assert 'href="changelog.html"' in docs[name][1], (name, "missing release notes navigation")
assert 'id="release-list"' in docs["changelog.html"][1]
assert 'id="log-search"' in docs["changelog.html"][1]
assert 'data-filter="preview"' in docs["changelog.html"][1]
assert 'src="changelog.js"' in docs["changelog.html"][1]
history = json.loads((ROOT / "release-history.json").read_text(encoding="utf-8"))
assert history["schema_version"] == 1
assert history["repository"] == "ZhongYeMay/MayOS"
assert len(history["releases"]) >= 59, "incomplete release history"
tags = [r["tag"] for r in history["releases"]]
assert len(tags) == len(set(tags)), "duplicate release tag in snapshot"
assert tags[0] == f"v{LINUX_STABLE}", "Linux64 stable release missing from snapshot"
stable = history["releases"][0]
assert stable["prerelease"] is False and stable["assets_count"] == 2
assert stable["iso_name"] == linux_iso and stable["url"] == linux_notes
assert re.fullmatch("[0-9a-f]{64}", stable["iso_sha256"])
assert f'id="linux64-original-digest">{stable["iso_sha256"]}</code>' in download
assert stable["iso_bytes"] > 0 and stable["published_at"][:10] in download
assert f'{stable["iso_bytes"] / 1048576:.1f} MiB' in download
dual = history["releases"][tags.index(f"v{OFFICIAL}")]
assert dual["prerelease"] is False and dual["assets_count"] == 4
assert history["releases"][tags.index("v0.5.4-beta.6")]["prerelease"] is True
print("PASS: Linux64 release, checksum, download size, four 1080p captures and historical channels")
assert f"v{HARDWARE_PREVIEW}" in tags, "hardware preview missing from the history snapshot"
assert f"v{CJK_PREVIEW}" in tags, "input method preview missing from the history snapshot"
assert f"v{MULTILINGUAL}" in tags, "display-language preview missing from the history snapshot"
assert f"v{CURRENT}" in tags, "installer release missing from the history snapshot"
assert "v0.5.0-pre1" in tags and "v0.3.0" in tags, "historical release omitted"
for entry in history["releases"]:
    assert entry["name"] and entry["published_at"]
    assert entry["url"] == "https://github.com/ZhongYeMay/MayOS/releases/tag/" + entry["tag"]
    assert isinstance(entry["prerelease"], bool)
    assert isinstance(entry["body"], str)
print("PASS: unchanged historical release notes snapshot, including prereleases; safe navigation")

from build_latest_feed import latest_feed

assert (ROOT / "update-latest-v1.txt").read_text(encoding="ascii") == latest_feed(
    (ROOT / "update-feed-v1.txt").read_text(encoding="utf-8")
), "Regenerate update-latest-v1.txt after editing the update feed"
print("PASS: latest update catalog is complete and fits the client transport")

assert (ROOT / "update-latest-beta-v1.txt").read_text(encoding="ascii") == latest_feed(
    (ROOT / "update-feed-v1.txt").read_text(encoding="utf-8"), include_beta=True
), "Regenerate update-latest-beta-v1.txt after editing the update feed"
