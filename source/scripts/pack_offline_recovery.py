"""Stage only the unprivileged rescue zipapp and instructions on standard media."""
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED


def stage_offline_recovery(overlay, stage):
    # stage is the build's fresh private workspace. No downloads or host executables.
    folder = Path(stage) / "recovery"
    folder.mkdir(mode=0o755, exist_ok=False)
    archive = folder / "MayOS-Recovery.pyz"
    src = Path(overlay)
    entries = {"__main__.py": b"from offline_recovery import main\nraise SystemExit(main())\n"}
    for filename in ("offline_recovery.py", "user_backup.py"):
        entries[filename] = (src / filename).read_bytes()
    with ZipFile(archive, "x") as z:
        for name, data in sorted(entries.items()):
            row = ZipInfo(name, (2026, 1, 1, 0, 0, 0))
            row.create_system = 3; row.external_attr = 0o100644 << 16
            z.writestr(row, data, compress_type=ZIP_DEFLATED, compresslevel=9)
    digest = sha256(archive.read_bytes()).hexdigest()
    (folder / "SHA256SUMS").write_text(digest + "  MayOS-Recovery.pyz\n", encoding="ascii")
    (folder / "README-zh.txt").write_bytes((src / "offline-recovery-zh.txt").read_bytes())
    return archive
