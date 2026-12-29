"""Транслятор, половина гостя: программа хозяина выглядит программой этого стола.

Картинку рисует хозяин на своей видеокарте. Здесь только место для неё, закрашенное цветом-ключом:
где ключ виден, там хозяин показывает себя. Любое окно, которое его закрывает, оказывается поверх программы.

Два режима: background (вместо обоев, под всеми окнами) и window (обычное окно с рамкой).
"""
from gi.repository import Gdk, Gtk

# Цвет-ключ, RGB. Тот же стоит в translator/host/Stage.cs.
KEY = (1 / 255, 0, 2 / 255)


def fill(c):
    c.set_source_rgb(*KEY)
    c.set_operator(1)  # SOURCE: ключ должен лечь точь-в-точь, без смешивания
    c.paint()
    c.set_operator(2)


class Backdrop(Gtk.Window):
    """Дно стола. over(c): что нарисовать поверх картинки, например значки."""

    def __init__(self, stage):
        # По этому имени openbox узнаёт дно стола.
        super().__init__(title="innerdesk-backdrop", type_hint=Gdk.WindowTypeHint.DESKTOP, app_paintable=True, accept_focus=True)
        self.stage, self.over = stage, None
        self.connect("draw", self.draw)
        self.connect("delete-event", lambda *_: True)
        self.connect("focus-in-event", lambda *_: stage.focus(self, True))
        self.connect("focus-out-event", lambda *_: stage.focus(self, False))
        Gdk.Screen.get_default().connect("size-changed", lambda _: self.fit())
        self.fit()

    def fit(self):
        g = Gdk.get_default_root_window()
        self.move(0, 0)
        self.set_default_size(g.get_width(), g.get_height())
        self.resize(g.get_width(), g.get_height())
        return False

    def draw(self, _, c):
        if self.stage.mode == "background":
            fill(c)
        else:
            c.set_source_rgb(0.10, 0.21, 0.36)
            c.paint()
        if self.over:
            self.over(c)
        return True


class Pane(Gtk.Window):
    """Программа хозяина в обычном окне. Закрыли: она возвращается на дно стола."""

    def __init__(self, stage, title, size, icon=None):
        super().__init__(title=title, window_position=Gtk.WindowPosition.CENTER)
        self.set_default_size(*size)
        if icon:
            self.set_icon(icon)
        self.stage, self.told = stage, None
        self.area = Gtk.DrawingArea()
        self.area.connect("draw", lambda _, c: fill(c) or True)
        self.add(self.area)
        self.connect("configure-event", lambda *_: self.tell() or False)
        self.area.connect("size-allocate", lambda *_: self.tell())
        self.connect("focus-in-event", lambda *_: stage.focus(self, True))
        self.connect("focus-out-event", lambda *_: stage.focus(self, False))
        self.connect("destroy", lambda *_: stage.set("background"))
        self.show_all()

    def tell(self):
        if (w := self.area.get_window()) is None:
            return
        _, x, y = w.get_origin()
        place = (x, y, self.area.get_allocated_width(), self.area.get_allocated_height())
        if place != self.told:
            self.told = place
            self.stage.bus.ask("stage.place", "window", *place)


class Stage:
    def __init__(self, bus, title="Stage", icon=None):
        self.bus, self.title, self.icon, self.mode, self.pane = bus, title, icon, "background", None
        self.backdrop = Backdrop(self)
        bus.ask("stage.place", "background")

    def focus(self, window, on):
        """Клавиши программы хозяина работают, только пока в фокусе её место."""
        if (window is self.pane) == (self.mode == "window"):
            self.bus.ask("stage.focus", on)
        return False

    def set(self, mode):
        if mode == self.mode:
            if self.pane:
                self.pane.present()
            return
        self.mode = mode
        if mode == "window":
            g = Gdk.get_default_root_window()
            self.pane = Pane(self, self.title, (g.get_width() * 3 // 5, g.get_height() * 3 // 5), self.icon)
        else:
            pane, self.pane = self.pane, None
            if pane:
                pane.destroy()
            self.bus.ask("stage.place", "background")
        self.backdrop.queue_draw()

    def toggle(self):
        self.set("background" if self.mode == "window" else "window")
