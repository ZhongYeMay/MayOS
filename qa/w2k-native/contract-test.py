"""Static negative tests; never creates a VM or stands in for actual evidence."""
from pathlib import Path
import hashlib, runpy, sys
qa=Path(__file__).resolve().parent
verify=runpy.run_path(str(qa/"verify-source.py"))
native=runpy.run_path(str(qa/"native.py"))
witness=runpy.run_path(str(qa/"check.py"))
def reject(f):
    try:f()
    except (ValueError,KeyError):return
    raise AssertionError("unsafe input accepted")
raw=(qa/"source-lock.tsv").read_bytes();expected=hashlib.sha256(raw).hexdigest()
assert expected==native["SOURCE"]
assert len(verify["parse_lock"](raw,expected))==678
reject(lambda:verify["parse_lock"](raw+b"x",expected))
reject(lambda:verify["parse_lock"](raw.replace(b"source/",b"source/../",1),hashlib.sha256(raw.replace(b"source/",b"source/../",1)).hexdigest()))
reject(lambda:native["main"]([]))
reject(lambda:witness["main"]([]))
reject(lambda:witness["verify_schema"]({}, {}, {}, {}))
assert len(native["NAMES_A"]+native["NAMES_B"])==17
assert "oobe-account" not in native["NAMES_B"] and "account" in native["OOBE"]
assert len(set(native["NAMES_A"]+native["NAMES_B"]))==17
print("PASS: source lock, five fail-closed negative cases, exact no-account 17-capture contract; no native run.")
