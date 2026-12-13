"""Local-only mpv process and event transport for MayOS Linux64."""
import json
import os
from pathlib import Path
import select
import socket
import subprocess

FORMATS = (".mp3", ".flac", ".mp4")
SUBTITLES = (".srt", ".vtt", ".ass", ".ssa")


def local_file(value, allowed):
    path = Path(value).absolute()
    if path.suffix.lower() not in allowed or not path.is_file():
        raise ValueError("Choose a supported local file.")
    # Arguments and JSON commands always use a full local path, never a URL.
    return path


def timestamp(seconds):
    minutes, seconds = divmod(max(0, int(seconds)), 60)
    hours, minutes = divmod(minutes, 60)
    return (f"{hours}:" if hours else "") + f"{minutes:02d}:{seconds:02d}"


class Playback:
    """One child per file. Only the inherited socketpair can control it."""

    def __init__(self, value, window_id, *, silent=False):
        self.path = local_file(value, FORMATS)
        self.buffer = bytearray()
        self.sock, peer = socket.socketpair()
        try:
            with peer:
                fd = peer.fileno()
                args = [
                    "mpv", "--no-config", "--no-terminal", "--no-load-scripts",
                    "--no-ytdl", "--no-osc", "--no-input-default-bindings",
                    "--no-input-vo-keyboard", "--no-resume-playback", "--no-autoload-files",
                    "--no-access-references", "--no-ordered-chapters", "--sub-auto=no",
                    "--audio-display=no", "--osd-level=0", "--keep-open=yes",
                    "--demuxer=lavf", "--demuxer-lavf-o=protocol_whitelist=file",
                    "--cache=no", "--demuxer-max-bytes=4MiB", "--demuxer-max-back-bytes=1MiB",
                    "--vd-lavc-threads=2", f"--input-ipc-client=fd://{fd}",
                ]
                if window_id:
                    args.extend(["--vo=x11", f"--wid={window_id}"])
                else:
                    args.append("--vo=null")
                if silent:
                    args.append("--ao=null")
                self.child = subprocess.Popen(
                    [*args, "--", os.fspath(self.path)], pass_fds=(fd,),
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            self.sock.close()
            raise
        self.sock.settimeout(.15)
        try:
            for index, name in enumerate(("time-pos", "duration", "pause", "eof-reached",
                                          "sub-visibility", "sid", "video-params")):
                self.send("observe_property", index, name)
        except OSError:
            self.close()
            raise

    def send(self, *command, request_id=0):
        data = json.dumps({"command": command, "request_id": request_id}).encode("utf-8")
        self.sock.sendall(data + b"\n")

    def seek(self, seconds):
        self.send("seek", max(0, seconds), "absolute+exact")

    def subtitle(self, filename):
        path = local_file(filename, SUBTITLES)
        self.send("sub-add", str(path), "select", request_id=1)
        self.send("set_property", "sub-visibility", True)

    def events(self):
        """Drain a bounded batch without blocking Tk when a partial line arrives."""
        for _ in range(8):
            if not select.select([self.sock], [], [], 0)[0]:
                return
            data = self.sock.recv(65536)
            if not data:
                raise BrokenPipeError("Playback stopped.")
            self.buffer.extend(data)
            if len(self.buffer) > 1024 * 1024:
                raise ValueError("Invalid player response.")
            while b"\n" in self.buffer:
                line, _, self.buffer = self.buffer.partition(b"\n")
                yield json.loads(line)

    def close(self):
        self.sock.close()
        if self.child.poll() is None:
            self.child.terminate()
            try:
                self.child.wait(timeout=.5)
            except subprocess.TimeoutExpired:
                self.child.kill()
                self.child.wait()
