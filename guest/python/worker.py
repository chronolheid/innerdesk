"""Исполняет одну программу окна или консоли внутри запертого процесса. Язык здесь настоящий CPython.

Границу держит не этот файл, а процесс вокруг него: свой номер пользователя, ни файлов, ни экрана, ни канала к хозяину.
Каждое слово отсюда перепроверяет тот, кто рисует окно (окно программы).
"""
import builtins
import json
import socket
import sys as real_sys
import time
import traceback
import types

wire = socket.socket(fileno=3)
source_file = wire.makefile("rb")
MAX_OPS, MAX_ROWS = 1500, 300


class Record(dict):
    def __getattr__(self, name):
        try:
            return self[name]
        except KeyError:
            raise AttributeError(f"поля «{name}» нет, есть: {', '.join(self)}") from None


def tell(m):
    wire.sendall(json.dumps(m, ensure_ascii=False, default=str).encode() + b"\n")


def hear():
    line = source_file.readline()
    if not line:
        raise SystemExit
    return json.loads(line, object_hook=Record)


class State:
    ops, rows, log, inputs = [], [], [], {}
    drawing = wipe = dirty = False
    click = None
    prompt, tail, tail_color = "> ", "", ""
    every, now, clock, width, columns, dark, key = 0.1, 0.0, 0, 600, 80, False, ""
    data = {}


def text(v):
    return "" if v is None else str(v)


def number(v, otherwise=0):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return otherwise
    return max(-10000.0, min(10000.0, v)) if v == v else otherwise


def put(name, *args):
    if not State.drawing:
        raise RuntimeError(f"ui.{name} работает только внутри def draw()")
    if len(State.ops) >= MAX_OPS:
        raise RuntimeError(f"больше {MAX_OPS} элементов в окне")
    State.ops.append([name, *args])


def pressed(label):
    if State.click is not None and State.click == label:
        State.click = None
        return True
    return False


class Ui:
    def text(self, text="", color=""): put("text", globals()["text"](text), globals()["text"](color))
    def same(self, x=0): put("same", number(x))
    def icon(self, icon, size=22): put("icon", text(icon), number(size, 22))
    def side(self, width=180): put("side", number(width, 180))
    def main(self): put("main")
    def line(self): put("line")
    def bar(self, value, text="", color=""): put("bar", number(value), globals()["text"](text), globals()["text"](color))
    def canvas(self, height=100): put("canvas", number(height, 100))
    def rect(self, x, y, width, height, color=""): put("rect", number(x), number(y), number(width), number(height), text(color))
    def circle(self, x, y, radius, color=""): put("circle", number(x), number(y), number(radius), text(color))
    def label(self, x, y, text, color=""): put("label", number(x), number(y), globals()["text"](text), globals()["text"](color))
    def width(self): return State.width

    def button(self, text, keys=""):
        text = globals()["text"](text)
        put("button", text, globals()["text"](keys))
        return pressed(text)

    def item(self, text, icon="", on=False, color=""):
        text = globals()["text"](text)
        put("item", text, globals()["text"](icon), bool(on), globals()["text"](color))
        return pressed(text)

    def input(self, text, hint=""):
        text = globals()["text"](text)
        put("input", text, globals()["text"](hint))
        return State.inputs.get(text, "")


class Sys(types.ModuleType):
    """sys для программ окна. Чего в нём нет, берётся из настоящего sys."""
    def rate(self, times): State.every = 1 / max(1.0, min(30.0, number(times, 10)))
    def time(self): return State.now
    def clock(self): return time.strftime("%H:%M")
    def dark(self): return State.dark
    def key(self): return State.key
    def log(self, *a): State.log.append(" ".join(map(str, a))[:300])
    def __getattr__(self, name): return getattr(real_sys, name)


class Con:
    def clear(self): State.rows, State.tail, State.wipe = [], "", True
    def prompt(self, text): State.prompt = str(text)[:40] + " "
    def width(self): return State.columns


class Store:
    def get(self, key, default=None): return State.data.get(str(key), default)

    def set(self, key, value):
        if value is not None and not isinstance(value, (str, int, float, bool)):
            raise TypeError("store.set хранит строку, число или true/false")
        if len(str(key)) > 60 or len(str(value)) > 60000:
            raise ValueError("store.set: слишком длинно")
        if value is None:
            State.data.pop(str(key), None)
        else:
            State.data[str(key)] = value
        State.dirty = True


class Remote:
    def __init__(self, name): self._name = name

    def __getattr__(self, name):
        def call(*args):
            tell({"ask": f"{self._name}.{name}", "args": args})
            m = hear()
            if "error" in m:
                raise RuntimeError(m["error"])
            return m.get("ok")
        return call


def show(*values, sep=" ", end="\n", color="", file=None, flush=False):
    line = (State.tail + sep.join(map(str, values)) + end).replace("\t", "    ")
    color = color or State.tail_color
    *rows, State.tail = line.split("\n")
    State.tail_color = color if State.tail else ""
    for r in rows:
        if len(State.rows) >= MAX_ROWS:
            raise RuntimeError(f"больше {MAX_ROWS} строк консоли за одно событие")
        State.rows.append([r[:400], str(color)])


space = {"__name__": "__main__", "__builtins__": builtins, "print": show, "ui": Ui(), "sys": Sys("sys"), "con": Con(), "store": Store()}


def why(e):
    if isinstance(e, SyntaxError):
        return f"строка {e.lineno}: {e.msg}"
    lines = [f.lineno for f in traceback.extract_tb(e.__traceback__) if f.filename == "программа"]
    return (f"строка {lines[-1]}: " if lines else "") + f"{type(e).__name__}: {e}"


while True:
    m = hear()
    error = None
    State.ops, State.rows, State.log, State.wipe, State.dirty = [], [], [], False, False
    for k in ("inputs", "click", "now", "clock", "width", "columns", "dark", "key", "data"):
        if k in m:
            setattr(State, k, m[k])
    try:
        if "source" in m:
            # Какие двери есть у программы, решает окно: на каждый вызов отвечает оно же.
            space.update({name: Remote(name) for name in m.get("doors", ())})
            exec(compile(m["source"], "программа", "exec"), space)
        else:
            if m.get("line") is not None and callable(space.get("command")):
                space["command"](m["line"])
            if callable(space.get("tick")):
                space["tick"]()
            if m.get("draw") and callable(space.get("draw")):
                State.drawing = True
                space["draw"]()
    except SystemExit:
        raise
    except MemoryError:
        error = "программе не хватило памяти"
    except BaseException as e:
        error = why(e)
    State.drawing = False
    if State.tail:
        State.rows.append([State.tail[:400], State.tail_color])
        State.tail = ""
    tell({"done": State.ops, "rows": State.rows, "wipe": State.wipe, "prompt": State.prompt, "every": State.every, "error": error, "log": State.log[-50:],
          "console": not callable(space.get("draw")), "listens": callable(space.get("command")), "data": State.data if State.dirty else None})
