"""Build local-only signed samples with a fresh ephemeral key. Never package test keys."""
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/"linux/apps"), str(ROOT/"scripts")]
import portable_store as store
from pack_portable import pack, sign


def keys(tmp):
    secret, pub = tmp/"private.pem", tmp/"test.der"
    subprocess.run([store.OPENSSL, "genpkey", "-algorithm", "ED25519", "-out", secret], check=True)
    subprocess.run([store.OPENSSL, "pkey", "-in", secret, "-pubout", "-outform", "DER",
                    "-out", pub], check=True)
    return secret, pub


def fixture(tmp, secret, theme=0, window=False):
    title = "Paper" if theme else "Ink"
    stem = title.lower()
    base = tmp/stem
    (base/"bin").mkdir(parents=True)
    (base/"data").mkdir()
    (base/"data/line.txt").write_text("Four paper tones" if theme else "Four shades of ink")
    cmd = ["cc", "-O2", "-Wall", "-Wextra", "-Werror", f"-DTHEME={theme}",
           str(ROOT/"tests/portable_sample.c"), "-o", str(base/"bin/main")]
    if window:
        cmd.extend(["-DWINDOW", "-lX11"])
    subprocess.run(cmd, check=True)
    dest = tmp/"Downloads"/(title + ".mayapp")
    dest.parent.mkdir(exist_ok=True)
    icon = ("00000fe008301818100810081fe810081fc810081f88100810081ff800000000" if theme
            else "0000018003c003c007e007e00ff00ff01ff81bf81bf80ff007e003c000000000")
    description = "查看四种暖色纸张的配色。" if theme else "查看四种蓝绿色墨水的配色。"
    m = pack(base, dest, secret, "org.example." + stem, title, "1.0.0", "bin/main", icon, description)
    return dest, m


def unsafe(tmp, secret, m, source_payload):
    """Negative fixture signed in the lab, not a path around the verifier."""
    data = store.encode(m)
    doc = store.MAGIC + len(data).to_bytes(4, "big") + data
    file = tmp/"Invalid.mayapp"
    file.write_bytes(doc + sign(doc, secret) + source_payload)
    return file

