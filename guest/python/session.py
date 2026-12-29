"""Сеанс LXDE: рамки окон (openbox), экран загрузки, стол и панель (lxpanel). Что закрылось само, поднимается снова.

lxsession здесь не нужен: выход, автозапуск и настройки X держат этот файл и служба.
"""
import os
import shutil
import signal
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
XDG = os.path.dirname(HERE) + "/xdg"
HOME = os.path.expanduser("~")
ENTER = os.environ.get("XDG_RUNTIME_DIR", "/tmp") + "/enter"
PARTS = {
    "openbox": ["openbox", "--config-file", XDG + "/openbox/innerdesk.xml", "--sm-disable"],
    "boot": ["python3", HERE + "/boot.py"],
    "desk": ["python3", HERE + "/desk.py"],
    "panel": ["lxpanel", "--profile", "innerdesk"],
    "model": ["python3", HERE + "/model.py"],
}
if not os.path.exists("/usr/bin/opencode"):
    del PARTS["model"]


def ready():
    for d in ("programs", "notes", "scripts", ".config/gtk-3.0", ".config/lxpanel/innerdesk/panels", "Templates", "Desktop", ".config/libfm", ".config/lxterminal", ".local/share/applications", ".cache"):
        os.makedirs(f"{HOME}/{d}", exist_ok=True)
    # Настройки программ LXDE игрок меняет сам, поэтому кладём их один раз.
    for name in ("gtk-3.0/settings.ini", "lxterminal/lxterminal.conf", "libfm/libfm.conf", "mimeapps.list"):
        if not os.path.exists(f"{HOME}/.config/{name}"):
            shutil.copy(f"{XDG}/{name}", f"{HOME}/.config/{name}")
    scripts = os.path.dirname(HERE) + "/share/scripts"
    for name in os.listdir(scripts) if os.path.isdir(scripts) else ():
        if not os.path.exists(f"{HOME}/scripts/{name}"):
            shutil.copy(f"{scripts}/{name}", f"{HOME}/scripts/{name}")
    subprocess.run(["xset", "s", "off", "-dpms"], check=False)
    subprocess.run(["xsetroot", "-solid", "black"], check=False) if shutil.which("xsetroot") else None
    subprocess.run(["setxkbmap", "-layout", "us,ru", "-option", "grp:alt_shift_toggle"], check=False)


def buttons():
    """Ярлыки, на которые ведут кнопки панели. Часть из них пишет стол, и панель ждёт их."""
    for place in (HOME + "/.config", XDG):
        try:
            with open(place + "/lxpanel/innerdesk/panels/panel") as f:
                return [w.strip()[3:] for w in f if w.strip().startswith("id=")]
        except OSError:
            pass
    return []


def main():
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    ready()
    live, born, falls, down = {}, {}, {}, set()
    entered = None
    places = (HOME + "/.local/share/applications/", os.path.dirname(HERE) + "/share/applications/", "/usr/share/applications/")
    while True:
        now = time.monotonic()
        # Экран загрузки упал: пускаем без него.
        if entered is None and (os.path.exists(ENTER) or "boot" in live and live["boot"].poll() is not None):
            entered = now
        for name, args in PARTS.items():
            p = live.get(name)
            if p is not None and p.poll() is None:
                continue
            if name == "boot" and p is not None or name in ("desk", "panel", "model") and entered is None:
                continue
            if p is not None and name not in down:
                down.add(name)
                falls[name] = falls.get(name, 0) + 1 if now - born[name] < 5 else 0
                print(f"session: {name} закрылся, код {p.returncode}", flush=True)
            # Стол не поднялся: панель всё равно нужна.
            if name == "panel" and now - entered < 8 and not all(any(os.path.exists(d + b) for d in places) for b in buttons()):
                continue
            # Падает сразу после запуска: каждый раз ждём дольше, а не крутим процессор.
            if falls.get(name, 0) and now - born[name] < min(30, 2 ** falls[name]):
                continue
            live[name], born[name] = subprocess.Popen(args, cwd=HOME, start_new_session=True), now
            down.discard(name)
            if name == "openbox":
                time.sleep(0.15)
        time.sleep(0.1 if entered is None or now - entered < 10 else 0.5)


if __name__ == "__main__":
    main()
