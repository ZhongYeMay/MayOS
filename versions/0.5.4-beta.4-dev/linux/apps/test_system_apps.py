"""Run the PDF and Clock workflows on an actual X11 display."""
from datetime import datetime, timedelta
import os
from pathlib import Path
import sys
import tempfile
import time

from PIL import ImageGrab

from mayos_clock import Clock
from mayos_pdf import Reader
from mayos_ui import setup


def write_pdf(path):
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 400 450]"
        b" /Resources << /Font << /F1 7 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 400 450]"
        b" /Resources << /Font << /F1 7 0 R >> >> /Contents 6 0 R >>",
    ]
    for message in (b"MayOS PDF integration test", b"Search target: Stardust"):
        content = b"BT /F1 24 Tf 35 390 Td (" + message + b") Tj ET\n"
        objects.append(b"<< /Length %d >>\nstream\n" % len(content) + content + b"endstream")
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    data = bytearray(b"%PDF-1.4\n")
    offsets = []
    for index, value in enumerate(objects, 1):
        offsets.append(len(data))
        data.extend(b"%d 0 obj\n" % index + value + b"\nendobj\n")
    start = len(data)
    data.extend(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1))
    for offset in offsets:
        data.extend(b"%010d 00000 n \n" % offset)
    data.extend(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" %
                (len(objects) + 1, start))
    path.write_bytes(data)


def wait(root, predicate, timeout=10):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        root.update()
        if predicate():
            return
        time.sleep(.02)
    raise AssertionError("Application state did not update")


def capture(root, path):
    root.update()
    x, y = root.winfo_rootx(), root.winfo_rooty()
    ImageGrab.grab(bbox=(x, y, x + root.winfo_width(), y + root.winfo_height()),
                   xdisplay=os.environ["DISPLAY"]).save(path)


def test_pdf(output):
    root = setup("MayOS PDF Reader", "940x690", (720, 380))
    reader = Reader(root)
    try:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "MayOS PDF test.pdf"
            write_pdf(path)
            reader.open_path(path)
            wait(root, lambda: not reader.busy)
            assert (reader.number, reader.total) == (1, 2), reader.status.get()
            reader.page.delete(0, "end")
            reader.page.insert(0, "2")
            reader.jump(None)
            wait(root, lambda: not reader.busy)
            assert reader.number == 2, reader.status.get()
            reader.go(1)
            wait(root, lambda: not reader.busy)
            reader.query.insert(0, "STARdUST")
            reader.search()
            wait(root, lambda: not reader.busy)
            assert reader.matches == [2] and reader.number == 2, reader.status.get()
            original = reader.picture.width()
            reader.zoom(250)
            wait(root, lambda: not reader.busy)
            assert reader.picture.width() > original, reader.status.get()
            capture(root, output / "MayOS-PDF-Reader.png")
            broken = path.with_name("invalid.pdf")
            broken.write_text("Invalid PDF")
            reader.open_path(broken)
            wait(root, lambda: not reader.busy)
            assert reader.path == path and reader.number == 2
    finally:
        reader.close()


def test_clock(output):
    root = setup("MayOS Clock", "520x435", (470, 420))
    clock = Clock(root)
    try:
        clock.duration.set("00:02")
        clock.toggle_timer()
        clock.toggle_timer()
        assert clock.timer_end is None and clock.timer_left > 0
        clock.toggle_timer()
        wait(root, lambda: clock.status.get() == "Timer finished")
        clock.toggle_watch()
        wait(root, lambda: clock.watch_display.cget("text") != "00:00.0")
        clock.toggle_watch()
        assert clock.watch_elapsed > 0 and clock.watch_start is None
        clock.reset_watch()
        assert clock.watch_elapsed == 0
        clock.alarm_input.set((datetime.now() + timedelta(hours=1)).strftime("%H:%M"))
        clock.set_alarm()
        assert clock.alarm_at > time.time()
        clock.alarm_at = time.time() - 1
        wait(root, lambda: clock.status.get() == "Alarm ringing")
        assert clock.alarm_at is None
        clock.duration.set("05:00")
        clock.toggle_timer()
        wait(root, lambda: clock.timer_display.cget("text") == "05:00")
        capture(root, output / "MayOS-Clock.png")
    finally:
        root.destroy()


if __name__ == "__main__":
    output = Path(sys.argv[1])
    output.mkdir(parents=True, exist_ok=True)
    test_pdf(output)
    test_clock(output)
    print("PASS: PDF open, jump, text search, zoom and invalid file; Clock timer, stopwatch and alarm")
