"""Разговор со службой гостя: строки JSON через /run/innerdesk/host.sock."""
import json
import socket
import time

DOOR = "/run/innerdesk/host.sock"
PATIENCE = 5  # сколько секунд скрипт терпит отказ «слишком часто»


class Error(Exception):
    """Хозяин отказал или не ответил."""


class Record(dict):
    """Запись: поля читаются через точку. ship.name и ship["name"] одно и то же."""

    def __getattr__(self, name):
        try:
            return self[name]
        except KeyError:
            raise AttributeError(f"поля «{name}» нет, есть: {', '.join(self)}") from None


def read(line):
    return json.loads(line, object_hook=Record)


class Link:
    def __init__(self, timeout=180):
        self._sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._sock.settimeout(timeout)
        try:
            self._sock.connect(DOOR)
        except OSError as e:
            raise Error(f"служба гостя не отвечает: {e.strerror}") from None
        self._file = self._sock.makefile("rb")
        self._n = 0
        self._events = []

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def close(self):
        self._file.close()
        self._sock.close()

    def _message(self):
        try:
            line = self._file.readline()
        except TimeoutError:
            raise Error("ответа вовремя нет") from None
        if not line:
            raise Error("связь закрыта")
        return read(line)

    def call(self, op, *args):
        """Спросить хозяина. Мост отбивает слишком частые вопросы: такой вопрос до него не дошёл, поэтому ждём и повторяем."""
        until = time.monotonic() + PATIENCE
        while True:
            try:
                return self._ask(op, *args)
            except Error as e:
                if not str(e).endswith("слишком часто") or time.monotonic() > until:
                    raise
            time.sleep(0.1)

    def _ask(self, op, *args):
        self._n += 1
        self._sock.sendall(json.dumps({"id": self._n, "op": op, "args": list(args)}, ensure_ascii=False).encode() + b"\n")
        while True:
            m = self._message()
            if "event" in m:
                self._events.append(m)
            elif m.get("id") == self._n:
                if "error" in m:
                    raise Error(m["error"])
                return m.get("ok")

    def events(self, names=(), seconds=None):
        """События по одному. Подписка начинается сразу, а не при первом чтении."""
        self.call("local.events")
        until = None if seconds is None else time.monotonic() + seconds
        return self._stream(tuple(names), until)

    def _stream(self, names, until):
        while True:
            if self._events:
                m = self._events.pop(0)
            else:
                left = None if until is None else until - time.monotonic()
                if left is not None and left <= 0:
                    return
                self._sock.settimeout(left)
                try:
                    line = self._file.readline()
                except TimeoutError:
                    return
                if not line:
                    raise Error("связь закрыта")
                m = read(line)
            if "event" in m and (not names or m["event"] in names):
                yield Record(name=m["event"], data=m.get("data"))
