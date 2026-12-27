"""Read-only parser contract fixtures; no QEMU, no guest or product acceptance."""
from pathlib import Path
import contextlib,io,os,re,runpy,sys,tempfile
qa=Path(__file__).resolve().parent
native=runpy.run_path(str(qa/"native.py"))
legacy=native["legacy"]
gate=native["wait_installed"]; record=native["w2k_installed_record"]
expected=native["W2K_SERIAL_GATES"]; new=native["W2K_NEW_SERIAL_GATES"]
source=(qa.parent.parent/"source/linux/installed/oobe.h").read_text()
# Read exact production field values rather than inventing label spellings.
decl=source.split("ob_steps[OB_COUNT] = {",1)[1].split("};",1)[0]
steps=tuple(re.findall(r'"([a-z]+)",INSTALL_ICON_[A-Z_]+',decl))
assert steps==native["OOBE"] and len(steps)==10
assert len(expected)==12 and new==frozenset("MayOS OOBE: "+v for v in
    ("language","time","network","appearance","pointer","updates"))
assert new.isdisjoint(legacy["INSTALLED_SERIAL_GATES"])
cases=[]
def ok(name,truth):
    assert truth,name
    cases.append(name);print("PASS "+name)
def rejects(name,fn):
    try:
        with contextlib.redirect_stdout(io.StringIO()):fn()
    except (ValueError,OSError):
        ok(name,True);return
    raise AssertionError("negative accepted: "+name)
def marker(label):return "MayOS OOBE: "+label
def encode(s):return s.encode("utf-8")
def service(i,pos):return encode(f"[{i:5d}.123456] start-desktop[42]: "+pos)+b"\r\n"
with tempfile.TemporaryDirectory(prefix="w2k-serial-contract-") as tmp:
    os.environ.update(native["W2K_CI_CONTEXT"])
    root=Path(tmp);os.environ["RUNNER_TEMP"]=str(root)
    work=root/"mayos-w2k-qa";work.mkdir(mode=0o700)
    phase=work/"vm-B";phase.mkdir(mode=0o700)
    serial=phase/"guest.uart"
    # Valid direct and actual service-envelope grammar alternating.
    events=tuple(marker(k) for k in steps)+("MayOS: desktop ready","MayOS Linux desktop: requesting power off via logind")
    lines=[(encode(m)+b"\n") if i%2==0 else service(i,m) for i,m in enumerate(events)]
    serial.write_bytes(b"".join(lines));serial.chmod(0o600)
    cur=0
    for i,pos in enumerate(events):
        out=gate(serial,pos,cur,.05)
        ok("ordered exact production gate "+str(i+1),out==cur+len(lines[i]))
        cur=out
    # Same legacy wording/record semantics for the existing six markers,
    # six additions get the same direct/exact journal-envelope grammar.
    for pos in expected:
        ok("direct and framed grammar "+pos,record(pos,pos) and
           record(service(4,pos).decode().rstrip("\r\n"),pos))
    for pos in new:
        ok("legacy allowlist remains closed "+pos,not legacy["installed_record"](pos,pos))
    p=marker("language")
    for label,line in (
        ("prefix injection","noise "+p),("suffix injection",p+" suffix"),
        ("ANSI decoration","\033[0m"+p),
        ("noncanonical timestamp","[04.123456] start-desktop[42]: "+p),
        ("bad service","[    4.123456] other[42]: "+p),
        ("pid overflow","start-desktop[2147483648]: "+p),
        ("zero pid","start-desktop[0]: "+p),
        ("wrong case","MayOS OOBE: Language"),
        ("unknown event","MayOS OOBE: private")):
        ok(label,not record(line,p))
    ok("unknown positive not accepted",not record("MayOS OOBE: private","MayOS OOBE: private"))
    rejects("cursor beyond file",lambda:gate(serial,p,cur+1,.02))
    rejects("cursor not LF boundary",lambda:gate(serial,p,1,.02))
    rejects("bool cursor",lambda:gate(serial,p,True,.02))
    rejects("negative cursor",lambda:gate(serial,p,-1,.02))
    rejects("already consumed cannot replay",lambda:gate(serial,p,cur,.02))
    rejects("unknown fixed event",lambda:gate(serial,"MayOS OOBE: private",0,.02))
    # Old helper must still reject the formerly forbidden event on the exact
    # vm-B path; new helper must reject any other branch/attempt/phase/path.
    rejects("old B6 gate not changed",lambda:legacy["wait_installed_serial"](serial,p,0,.02))
    a=work/"vm-A";a.mkdir(mode=0o700)
    q=a/"guest.uart";q.write_bytes(encode(p)+b"\n")
    rejects("phase A rejected",lambda:gate(q,p,0,.02))
    alt=root/"other"/"vm-B";alt.mkdir(parents=True,mode=0o700)
    q=alt/"guest.uart";q.write_bytes(encode(p)+b"\n")
    rejects("wrong owned root despite matching suffix",lambda:gate(q,p,0,.02))
    q=phase/"not-uart";q.write_bytes(encode(p)+b"\n")
    rejects("wrong file name",lambda:gate(q,p,0,.02))
    rejects("relative path",lambda:gate(Path("vm-B/guest.uart"),p,0,.02))
    for key,value in (("GITHUB_REF","refs/heads/ci/mayos-esd-native-qa"),("GITHUB_REF","refs/heads/ci/mayos-w2k-native-qa"),("GITHUB_REF","refs/heads/ci/mayos-w2k-native-qa3"),("GITHUB_REF","refs/heads/ci/mayos-w2k-native-qa4"),("GITHUB_REF","refs/heads/ci/mayos-w2k-native-qa5"),("GITHUB_REF","refs/heads/ci/mayos-w2k-native-qa6"),("GITHUB_REF","refs/heads/ci/mayos-w2k-native-qa7"),("GITHUB_REF","refs/heads/ci/mayos-w2k-native-qa8"),("GITHUB_RUN_ATTEMPT","2"),
                      ("MAYOS_QA_BOTH_PHASES","unapproved"),("RUNNER_ENVIRONMENT","self-hosted")):
        old=os.environ[key];os.environ[key]=value
        rejects("wrong reviewed context "+key,lambda:gate(serial,p,0,.02));os.environ[key]=old
    phase.chmod(0o755)
    rejects("nonprivate phase dir",lambda:gate(serial,p,0,.02));phase.chmod(0o700)
    work.chmod(0o755)
    rejects("nonprivate work dir",lambda:gate(serial,p,0,.02));work.chmod(0o700)
    serial.write_bytes(encode(p));rejects("incomplete LF record",lambda:gate(serial,p,0,.02))
    serial.write_bytes(encode("log: "+p)+b"\n");rejects("substring record rejected",lambda:gate(serial,p,0,.02))
    serial.write_bytes(encode(p)+b"\nMAYOS_INSTALL_FAILED=failure\n")
    rejects("failure marker overrides positive",lambda:gate(serial,p,0,.02))
    serial.write_bytes(encode(p)+b"\nMayOS OOBE: save failed\n")
    rejects("save failure overrides positive",lambda:gate(serial,p,0,.02))
    with serial.open("wb") as f:f.truncate(4*legacy["MIB"])
    rejects("oversize UART",lambda:gate(serial,p,0,.02))
    serial.write_bytes(encode(p)+b"\n")
    serial.chmod(0o666)
    rejects("group or world writable file",lambda:gate(serial,p,0,.02));serial.chmod(0o600)
    other=phase/"original";serial.rename(other);serial.symlink_to(other)
    rejects("symlink UART",lambda:gate(serial,p,0,.02));serial.unlink();os.link(other,serial)
    rejects("multiply-linked UART",lambda:gate(serial,p,0,.02));serial.unlink();other.rename(serial)
    serial.unlink();os.mkfifo(serial,0o600)
    rejects("FIFO must not open/block",lambda:gate(serial,p,0,.02));serial.unlink()
    serial.write_bytes(encode(p)+b"\n")
    phase.rename(work/"real-B");phase.symlink_to(work/"real-B",target_is_directory=True)
    rejects("symlink phase directory",lambda:gate(serial,p,0,.02))
print("RESULT "+str(len(cases))+" "+str(len(cases))+" local exact/source-derived parser checks; zero VM proof.")
