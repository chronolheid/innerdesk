"""Экран загрузки гостя и вход. Первое окно сеанса: стол открывается, только когда хозяин сказал «enter».

Сначала идёт настоящий журнал ядра, за ним строки хозяина: что он сам сейчас загружает.
Закончил, но не знает, кто перед ним: здесь же спрашивает имя, как консоль Linux.
"""
import base64
import os
import re

from innerdesk.bus import Bus, fit
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, Pango
import gi

gi.require_version("PangoCairo", "1.0")
from gi.repository import PangoCairo  # noqa: E402

BOX = os.environ.get("XDG_RUNTIME_DIR", "/tmp")
ENTER, DESK = BOX + "/enter", BOX + "/desk"
MARKS = {"ok": ("  OK  ", "#18b218"), "warn": (" WARN ", "#b29418"), "fail": ("FAILED", "#dc3232")}
MOODS = {"bad": "#dc3232", "warm": "#b29418", "good": "#18b218"}
GRAY, WHITE, BLUE, GOLD, CYAN = "#b2b2b2", "#f0f0f0", "#606eff", "#b2a24a", "#18b2b2"
TAG = 9  # знаков занимает отметка в скобках
esc = GLib.markup_escape_text


def paint(color, text):
    return f'<span foreground="{color}">{esc(text)}</span>'


class Boot(Gtk.Window):
    def __init__(self):
        # Без оконного менеджера: он в это время раскладывает под нами окна стола.
        super().__init__(type=Gtk.WindowType.POPUP, app_paintable=True)
        self.add_events(Gdk.EventMask.KEY_PRESS_MASK)
        self.held = self.ready = False
        self.bus = Bus()
        self.icons, self.head, self.lines, self.job, self.hint = [], [], [], "", ""
        self.login, self.typed, self.sent = None, "", False
        self.tick, self.seen, self.left, self.met = 0, False, None, False
        self.kernel, self.past = self.dmesg(), []
        if self.kernel:
            self.bus.ask("boot.kernel", "\n".join(self.kernel)[-30000:])
        self.connect("draw", self.draw)
        self.connect("key-press-event", self.key)
        self.connect("delete-event", lambda *_: True)
        # До ответа на boot.look события пропускаем: он принесёт всё сразу.
        self.bus.on("boot", lambda m: self.met and self.take(m))
        self.bus.on("screen", lambda d: (fit(d.w, d.h), GLib.timeout_add(150, self.cover)))
        self.bus.ask("local.screen", then=lambda s: (fit(*s), self.cover()))
        self.bus.ask("boot.look", then=self.meet, fail=lambda _: self.enter())
        Gdk.Screen.get_default().connect("size-changed", lambda _: self.cover())
        self.cover()
        self.show_all()
        GLib.timeout_add(120, self.step)

    @staticmethod
    def dmesg():
        try:
            with open("/run/innerdesk/dmesg", errors="replace") as f:
                return [re.sub(r"^<\d+>", "", x.rstrip()) for x in f][-120:]
        except OSError:
            return []

    def cover(self):
        g = Gdk.get_default_root_window()
        self.move(0, 0)
        self.set_default_size(g.get_width(), g.get_height())
        self.resize(g.get_width(), g.get_height())
        self.queue_draw()
        return False

    # --- Что говорит хозяин ---

    def meet(self, m):
        self.met = True
        for one in m.icons:
            try:
                loader = GdkPixbuf.PixbufLoader()
                loader.write(base64.b64decode(one.data))
                loader.close()
                self.icons.append(loader.get_pixbuf().scale_simple(max(1, one.w), max(1, one.h), GdkPixbuf.InterpType.HYPER))
            except (GLib.Error, ValueError):
                pass
        self.take(m)

    def take(self, m):
        if not m:
            return
        if m.get("lines"):
            self.lines += [(x[0], x[1]) for x in m.lines]
            del self.lines[:-400]
        self.head = m.get("head") or self.head
        self.job, self.hint = m.get("job", self.job) or "", m.get("hint", self.hint) or ""
        if "login" in m:
            fresh = m.login or None
            if fresh != self.login:
                if self.sent:
                    self.typed = ""
                self.sent = False
            self.login = fresh
            self.submit()
        if m.get("enter"):
            self.enter()
        self.queue_draw()

    def enter(self):
        """Хозяин впустил. Стол поднимается за этим окном, и оно уходит, когда там уже есть на что смотреть."""
        if self.left is None:
            self.left, self.login = 60, None
            open(ENTER, "w").close()
            if self.held:
                Gdk.Display.get_default().get_default_seat().ungrab()

    def hold(self):
        """Фокуса у окна без менеджера нет: берём клавиатуру сами и сразу, чтобы набранное до вопроса не пропало."""
        seat = Gdk.Display.get_default().get_default_seat()
        self.held = seat.grab(self.get_window(), Gdk.SeatCapabilities.KEYBOARD, True, None, None, None, None) == Gdk.GrabStatus.SUCCESS

    def step(self):
        self.tick += 1
        if self.kernel:
            # Журнал ядра уже прошёл: показываем его быстро, как при обычной загрузке.
            n = max(3, len(self.kernel) // 6)
            self.past += [("kernel", x) for x in self.kernel[:n]]
            del self.kernel[:n]
            self.queue_draw()
        if self.get_mapped() and not self.held and self.left is None:
            self.hold()
        if not self.seen and (self.held or self.tick > 30):
            self.seen = True
            GLib.timeout_add(120, lambda: self.bus.ask("boot.shown") or False)
        self.get_window().raise_()
        if self.left is not None:
            self.left -= 1
            if os.path.exists(DESK) and self.left > 5:
                self.left = 5
            if self.left == 0:
                self.hide()
                self.bus.ask("boot.gone", then=lambda _: Gtk.main_quit(), fail=lambda _: Gtk.main_quit())
        elif self.job or self.login:
            self.queue_draw()
        return True

    # --- Рисование ---

    def text(self, c, x, y, markup, width=0):
        o = self.create_pango_layout("")
        o.set_font_description(Pango.FontDescription("DejaVu Sans Mono 10"))
        o.set_markup(markup, -1)
        if width:
            o.set_width(width * Pango.SCALE)
            o.set_wrap(Pango.WrapMode.CHAR)
        c.move_to(x, y)
        PangoCairo.show_layout(c, o)
        return o.get_pixel_size()

    def draw(self, _, c):
        w, h = self.get_allocated_width(), self.get_allocated_height()
        c.set_source_rgb(0, 0, 0)
        c.paint()
        x, y, tall = 12, 12, 0
        # Значки всегда на виду: один из них хозяин обязан показать по лицензии.
        for p in self.icons:
            Gdk.cairo_set_source_pixbuf(c, p, x, y)
            c.paint()
            x, tall = x + p.get_width() + 18, max(tall, p.get_height())
        y += tall + (12 if tall else 0)
        c.set_source_rgb(1, 1, 1)
        for line in self.head:
            row = "   ".join(paint(WHITE if i.label == "Welcome to" else BLUE, i.label + (" " if i.label == "Welcome to" else ": ")) + paint(MOODS.get(i.mood) or (CYAN if i.label in ("Welcome to", "Developer", "Engine") else GOLD), i.text) for i in line)
            y += self.text(c, 12, y, row)[1]
        y += 8
        one = self.text(c, 0, -100, "M")
        tail = 1 + (4 if self.login else 0)
        room = max(1, (h - y - 16) // one[1] - tail)
        wide = max(20, (w - 24) // one[0] - TAG)
        rows = []
        for mark, text in (self.past + self.lines)[-room:]:
            tag, color = MARKS.get(mark, (None, None))
            low = text.lower()
            tone = MOODS["bad"] if mark == "fail" or not mark and ("error" in low or "exception" in low) else MOODS["warm"] if mark == "warn" or not mark and "warning" in low else GRAY
            if mark == "kernel":
                # Время ядра само стоит в скобках: отметка ему не нужна, как и в настоящей загрузке.
                rows.append(paint(GRAY, text[:wide + TAG]))
                continue
            for i in range(0, max(1, len(text)), wide):
                rows.append((paint(GRAY, "[") + paint(color, tag) + paint(GRAY, "] ") if tag and i == 0 else " " * TAG) + paint(tone, text[i:i + wide]))
        for row in rows[-room:]:
            self.text(c, 12, y, row)
            y += one[1]
        if self.login:
            y += one[1] // 2
            for text, tone in ((self.login.get("why"), MOODS["warm"]), (self.login.get("text"), WHITE)):
                if text:
                    y += self.text(c, 12, y, paint(tone, text), w - 24)[1]
            if self.login.get("ask"):
                self.text(c, 12, y, paint(CYAN, self.login["ask"] + ": ") + paint(WHITE, self.typed) + (paint(WHITE, "█") if self.tick % 8 < 4 and not self.sent else ""))
        elif self.job and self.left is None:
            at = self.tick % 10
            at = 10 - at if at > 5 else at
            stars = "".join("*" if abs(i - at) <= 1 else " " for i in range(6))
            self.text(c, 12, y, paint(GRAY, "[") + paint(MOODS["bad"], stars) + paint(GRAY, "] ") + paint(WHITE, self.job[:wide]))
        if self.hint:
            size = self.text(c, 0, -100, paint(WHITE, self.hint))
            self.text(c, w - 12 - size[0], h - 8 - size[1], paint(WHITE, self.hint))
        return True

    def key(self, _, e):
        if self.sent or self.left is not None:
            return True
        if e.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            self.ready = True
            self.submit()
        elif e.keyval == Gdk.KEY_BackSpace:
            self.typed = self.typed[:-1]
        elif not e.state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.MOD1_MASK):
            char = chr(Gdk.keyval_to_unicode(e.keyval) or 0)
            if char.isprintable() and char != "\0" and len(self.typed) < 40:
                self.typed += char
        self.queue_draw()
        return True

    def submit(self):
        """Имя уходит, когда его спросили и нажат Enter, в любом порядке."""
        if self.ready and self.login and self.login.get("ask") and not self.sent:
            self.ready = False
            if self.typed.strip():
                self.sent = True
                self.bus.ask("boot.login", self.typed.strip(), fail=lambda _: setattr(self, "sent", False))


if __name__ == "__main__":
    GLib.set_prgname("boot")
    Boot()
    Gtk.main()
