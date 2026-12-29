"""Стол по умолчанию: программа хозяина на дне, над ней обычный LXDE. Хозяин кладёт рядом свой desk.py и получает свой стол."""
import os

from innerdesk.bus import Bus, fit
from gi.repository import GLib, Gtk

import stage


def main():
    GLib.set_prgname("innerdesk")
    bus = Bus()
    place = stage.Stage(bus, os.environ.get("INNERDESK_TITLE", "InnerDesk"))
    place.backdrop.show_all()
    bus.on("screen", lambda d: (fit(d.w, d.h), GLib.timeout_add(200, place.backdrop.fit)))
    bus.on("stage", lambda d: place.set(d.mode))
    # Знак экрану загрузки: на столе уже есть на что смотреть.
    open(os.environ.get("XDG_RUNTIME_DIR", "/tmp") + "/desk", "w").close()
    Gtk.main()


if __name__ == "__main__":
    main()
