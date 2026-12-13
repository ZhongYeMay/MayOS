#!/usr/bin/python3
"""Run the real player on X11 with generated media and an audio null sink."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
from unittest.mock import patch

from PIL import ImageGrab

from mayos_media import timestamp
from mayos_player import Player, setup


def fixtures(directory):
    def make(*args):
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin",
                        "-f", "lavfi", "-i", "sine=frequency=440:duration=8",
                        *args], check=True, timeout=25)

    mp3 = directory / "01 音楽 & space.MP3"
    flac = directory / "02 Sound.flac"
    mp4 = directory / "03 Eclipse.mp4"
    make(mp3)
    make(flac)
    # Original moving eclipse. No downloaded songs, videos or external URLs.
    make("-f", "lavfi", "-i",
         "color=black:size=640x360:rate=15:duration=8,"
         "geq=lum='if(lt(hypot(X-320,Y-165),106),"
         "if(lt(hypot(X-164-27*T,Y-147),93),30,230),"
         "if(lt(mod(X*2027+Y*57,1301),1),162,24))':cb=128:cr=128",
         "-c:v", "mpeg4", "-q:v", "4", "-c:a", "aac", mp4)
    subtitle = directory / "04 A caption.srt"
    subtitle.write_text("1\n00:00:01,000 --> 00:00:06,000\nMayOS  /  Eclipse\n", encoding="utf-8")
    return mp3, flac, mp4, subtitle


def save(root, path):
    x, y = root.winfo_rootx(), root.winfo_rooty()
    picture = ImageGrab.grab(bbox=(x, y, x + root.winfo_width(), y + root.winfo_height()),
                             xdisplay=os.environ["DISPLAY"])
    picture.save(path)
    return picture


def verify(directory, output):
    mp3, flac, mp4, subtitle = fixtures(directory)
    root = setup("MayOS Media Player", "930x610", (640, 365), icon_name="Player")
    app = Player(root, silent=True)

    def wait(until, timeout=8):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            root.update()
            app.poll()
            if until():
                return
            time.sleep(.03)
        raise AssertionError((app.status.get(), app.loaded, app.time, app.duration, app.paused))

    try:
        root.update()
        original = root.geometry()
        root.geometry("640x409")
        wait(lambda: root.winfo_width() == 640)
        for widget in (*app.controls, app.volume_label, app.volume):
            assert widget.winfo_ismapped() and widget.winfo_width() >= widget.winfo_reqwidth(), widget
        root.geometry(original)
        wait(lambda: root.winfo_width() == 930)
        print("PASS complete transport controls and Volume label at minimum width")
        assert timestamp(3605) == "1:00:05" and timestamp(-1) == "00:00"
        with patch("mayos_player.shutil.which", return_value=None):
            app.open_path(mp3)
            assert not app.playback and "mayos-install-player" in app.status.get()
        app.open_path("https://example.invalid/video.mp4")
        assert not app.playback
        with patch("mayos_player.filedialog.askopenfilename", return_value=""):
            app.open_dialog()
            assert not app.playback
        print("PASS missing backend guidance, nonlocal path rejected, cancel")
        for path in (mp3, flac, mp4):
            previous = app.playback
            app.open_path(path)
            if previous:
                assert previous.child.poll() is not None
            wait(lambda: app.loaded and 7.8 < app.duration < 8.3 and app.time > .2)
            app.play.focus_force()
            root.update()
            app.play.event_generate("<space>")
            wait(lambda: app.paused)
            width = app.progress.winfo_width()
            app.drag(SimpleNamespace(x=width // 4))
            app.release(SimpleNamespace(x=width // 2))
            wait(lambda: 3.6 < app.time < 4.3)
            after_seek = app.time
            app.play.invoke()
            wait(lambda: not app.paused and app.time > after_seek + .2)
            app.play.invoke()
            wait(lambda: app.paused)
            print(f"PASS {path.suffix} decode, pause, drag to {after_seek:.2f}s, resume")
            assert app.subtitles.instate(["!disabled"]) == (path == mp4)
            if path == flac:
                save(root, output / "MayOS-Player-Audio.png")
        app.add_subtitle(subtitle)
        wait(lambda: app.subtitle_id and app.sub_visible)
        # Let the X11 child submit the frame before inspecting its pixels.
        time.sleep(.25)
        root.update()
        picture = save(root, output / "MayOS-Player.png")
        offset = app.canvas.winfo_rooty() - root.winfo_rooty() - 61
        assert picture.getpixel((560, 255 + offset))[0] > 170, "Expected the bright part of the video frame"
        assert picture.getpixel((290, 255 + offset))[0] < 90, "Expected the dark part of the video frame"
        # The star field contains sparse grey specks, but no white text.
        def white_pixels(frame):
            return sum(frame.crop((300, 435 + offset, 630, 490 + offset)).convert("L").histogram()[180:])

        assert white_pixels(picture) > 100, "Subtitle was not drawn"
        app.captions.invoke()
        wait(lambda: not app.sub_visible)
        time.sleep(.25)
        root.update()
        hidden = save(root, output / "MayOS-Player-NoCC.png")
        assert white_pixels(hidden) < 20, "Subtitle still drawn while hidden"
        app.captions.invoke()
        wait(lambda: app.sub_visible)
        print("PASS decoded video and external SRT visible; captions can be hidden and restored")
        for ext in (".vtt", ".ass", ".ssa"):
            alternate = directory / ("caption" + ext)
            if ext == ".ssa":
                alternate.write_text(
                    "[Script Info]\nScriptType: v4.00\n[Events]\n"
                    "Format: Marked, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
                    "Dialogue: Marked=0,0:00:01.00,0:00:06.00,Default,,0,0,0,,MayOS\n",
                    encoding="utf-8")
            else:
                subprocess.run(["ffmpeg", "-loglevel", "error", "-nostdin", "-i",
                                subtitle, alternate], check=True, timeout=10)
            previous_id = app.subtitle_id
            app.add_subtitle(alternate)
            wait(lambda: app.subtitle_id and app.subtitle_id != previous_id)
            print(f"PASS selected external {ext} subtitle track")
        app.seek(7.8)
        app.toggle()
        wait(lambda: app.eof)
        app.play.invoke()
        wait(lambda: not app.eof and not app.paused and .1 < app.time < 2)
        print("PASS replay after end of file")
        before = app.playback
        app.open_path(directory / "missing.mp4")
        assert before is app.playback
        bad = directory / "bad.mp4"
        bad.write_bytes(b"not a movie")
        app.open_path(bad)
        wait(lambda: app.playback is None)
        assert not app.loaded and not app.time and not app.duration
        assert app.progress.instate(["disabled"])
        app.open_path(flac)
        wait(lambda: app.loaded and app.time > .2)
        print("PASS missing media preserves playback, corrupt media resets, valid media recovers")
    finally:
        child = app.playback.child if app.playback else None
        app.close()
        if child:
            assert child.poll() is not None


if __name__ == "__main__":
    output = Path(sys.argv[1])
    output.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(prefix="mayos-media-") as tmp:
        verify(Path(tmp), output)
