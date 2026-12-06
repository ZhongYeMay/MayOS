"""Exercise local editing and recovery with real Tk widgets."""
import hashlib
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

from PIL import ImageGrab

from mayos_editor import Editor, decode
from mayos_ui import setup

samples = [
    ("GB18030", "gb18030", "简体中文"),
    ("Big5", "big5", "繁體中文"),
    ("Shift-JIS (CP932)", "cp932", "日本語"),
    ("Korean (CP949)", "cp949", "한글"),
    ("Windows-1252", "cp1252", "café"),
]

for label, codec, text in samples:
    assert decode(text.encode(codec), label) == (text, label, "\n")
assert decode(b"\xef\xbb\xbf" + "你好".encode(), "Auto")[1] == "UTF-8 BOM"
assert decode("日本語\r\n한국어".encode("utf-16"), "Auto") == ("日本語\n한국어", "UTF-16 LE", "\r\n")

output = Path(sys.argv[1])
with tempfile.TemporaryDirectory() as work:
    base = Path(work)
    state = base / "drafts"
    original = base / "日本語メモ.txt"
    original.write_bytes("日本語\r\n日本語\r\n".encode("cp932"))
    window = setup("MayOS Text Editor", "780x570", (590, 330), icon_name="Editor")
    editor = Editor(window, state)
    editor.load(original, "Shift-JIS (CP932)")
    assert not editor.dirty
    editor.show_search()
    editor.query.set("日本語")
    editor.replacement.set("東京")
    editor.find()
    assert editor.text.tag_ranges("match")
    editor.replace_all()
    assert editor.value() == "東京\n東京\n"
    window.update()
    editor.store_draft()
    draft = editor.draft
    assert draft.is_file() and editor.dirty
    assert (draft.stat().st_mode & 0o777) == 0o600
    # Closing the display without the editor's close handler leaves a crash draft.
    window.destroy()
    window = setup("MayOS Text Editor", "780x570", (590, 330), icon_name="Editor")
    editor = Editor(window, state)
    assert editor.restore(draft)
    assert editor.dirty and editor.encoding.get() == "Shift-JIS (CP932)"
    assert editor.digest == hashlib.sha256(original.read_bytes()).hexdigest()
    original.write_bytes(b"external change")
    with patch("mayos_editor.messagebox.askyesno", return_value=False):
        assert not editor.save()
    assert original.read_bytes() == b"external change"
    target = base / "Saved.txt"
    editor.encoding.set("UTF-8")
    assert editor.save(target) and not editor.draft.exists()
    assert target.read_bytes() == "東京\r\n東京\r\n".encode()
    editor.show_search()
    editor.query.set("東京")
    editor.find()
    window.update()
    window.geometry("590x330")
    window.update()
    assert editor.footer.winfo_ismapped()
    assert editor.footer.winfo_y() + editor.footer.winfo_height() <= window.winfo_height()
    assert editor.text.winfo_height() > 80
    window.geometry("780x570")
    window.update()
    x, y = window.winfo_rootx(), window.winfo_rooty()
    ImageGrab.grab(bbox=(x, y, x + window.winfo_width(), y + window.winfo_height())).save(
        output / "MayOS-Text-Editor.png")
    window.destroy()
print("PASS editor CJK encodings, search, replace, recovery, disk conflicts and save")
