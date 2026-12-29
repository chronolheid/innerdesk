"""Вопросы и события через цикл GTK: окно никогда не ждёт хозяина."""
import json
import socket

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

from .link import DOOR, read  # noqa: E402


class Bus:
    def __init__(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.connect(DOOR)
        self.sock.setblocking(False)
        self.inbox, self.outbox, self.n = bytearray(), bytearray(), 0
        self.waiting, self.heard = {}, {}
        self.writing = False
        GLib.io_add_watch(self.sock.fileno(), GLib.PRIORITY_DEFAULT, GLib.IO_IN | GLib.IO_HUP, self._read)
        self.ask("local.events")

    def ask(self, op, *args, then=None, fail=None):
        self.n += 1
        self.waiting[self.n] = (then, fail)
        self._put({"id": self.n, "op": op, "args": list(args)})

    def _put(self, m):
        self.outbox += json.dumps(m, ensure_ascii=False).encode() + b"\n"
        self._flush()

    def _flush(self, *_):
        while self.outbox:
            try:
                del self.outbox[: self.sock.send(self.outbox[:65536])]
            except BlockingIOError:
                if not self.writing:
                    self.writing = True
                    GLib.io_add_watch(self.sock.fileno(), GLib.PRIORITY_DEFAULT, GLib.IO_OUT, self._flush)
                return True
            except OSError:
                break
        self.writing = False
        return False

    def on(self, name, act):
        self.heard.setdefault(name, []).append(act)
        return lambda: self.heard[name].remove(act)

    def _read(self, *_):
        try:
            data = self.sock.recv(1 << 18)
        except BlockingIOError:
            return True
        except OSError:
            data = b""
        if not data:
            # Служба закрылась: сеанс поднимет окна заново вместе с ней.
            Gtk.main_quit()
            return False
        self.inbox += data
        while (end := self.inbox.find(b"\n")) >= 0:
            m = read(bytes(self.inbox[:end]))
            del self.inbox[: end + 1]
            try:
                if "event" in m:
                    for act in list(self.heard.get(m["event"], [])):
                        act(m.get("data"))
                    continue
                then, fail = self.waiting.pop(m["id"], (None, None))
                if "error" in m:
                    if fail:
                        fail(m["error"])
                elif then:
                    then(m.get("ok"))
            except Exception:
                # Ошибка одного окна не должна остановить остальные.
                import traceback
                traceback.print_exc()
        return True


def fit(w, h):
    """Размер экрана как у окна хозяина. Монитора за ним нет, поэтому нужный режим добавляем сами."""
    import re
    import subprocess

    from gi.repository import Gdk
    g = Gdk.get_default_root_window()
    if (g.get_width(), g.get_height()) == (w, h):
        return
    out = subprocess.run(["xrandr"], capture_output=True, text=True).stdout
    output = (re.search(r"^(\S+) connected", out, re.M) or [None, "Virtual-1"])[1]
    if not re.search(rf"^\s+{w}x{h}\s", out, re.M):
        clock = (w + 160) * (h + 30) * 60 / 1e6
        mode = [f"{clock:.2f}", w, w + 48, w + 80, w + 160, h, h + 3, h + 8, h + 30, "+hsync", "-vsync"]
        subprocess.run(["xrandr", "--newmode", f"{w}x{h}", *map(str, mode)], check=False, stderr=subprocess.DEVNULL)
        subprocess.run(["xrandr", "--addmode", output, f"{w}x{h}"], check=False)
    subprocess.run(["xrandr", "--output", output, "--mode", f"{w}x{h}"], check=False)
