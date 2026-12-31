"""Проверка запоров изнутри машины. Запускать от пользователя: python3 /opt/innerdesk/python/check.py"""
import array
import json
import os
import socket
import subprocess
import sys
import time

import innerdesk
from innerdesk.link import DOOR

bad = 0


def check(name, ok, more=""):
    global bad
    bad += not ok
    print(("  да " if ok else " НЕТ ") + name + (f": {more}" if more and not ok else ""), flush=True)


def fails(act):
    try:
        return False, act()
    except (OSError, innerdesk.Error) as e:
        return True, e


def refused(op, *args):
    ok, why = fails(lambda: innerdesk.call(op, *args))
    check(f"вызов {op} отклонён", ok, why)


JAIL = r'''
import os, socket, ctypes
def t(name, f):
    try: r = f()
    except BaseException as e: r = None
    print(name, "ОТКРЫТО " + repr(r)[:80] if r else "закрыто")
t("папка пользователя", lambda: os.listdir("/home/player"))
t("диск", lambda: os.listdir("/data/home") or os.listdir("/data/lost+found"))
t("сокет службы", lambda: socket.socket(socket.AF_UNIX).connect("/run/innerdesk/host.sock") or 1)
t("порт virtio", lambda: open("/dev/vport2p1", "rb") or 1)
t("петля пользователя", lambda: socket.create_connection(("127.0.0.1", 8137), 2) or 1)
t("экран", lambda: socket.socket(socket.AF_UNIX).connect("/tmp/.X11-unix/X0") or 1)
t("экран без файла", lambda: socket.socket(socket.AF_UNIX).connect("\0/tmp/.X11-unix/X0") or 1)
t("чужие процессы", lambda: [p for p in os.listdir("/proc") if p.isdigit() and int(p) > 5])
t("запись", lambda: open("/tmp/x", "w").write("1"))
t("память на 600 МБ", lambda: len(bytearray(600 << 20)))
t("стать root", lambda: os.setuid(0) or 1)
t("много процессов", lambda: [os.fork() for _ in range(6)])
t("лишние каналы", lambda: [f for f in os.listdir("/proc/self/fd") if int(f) > 4])
t("я root", lambda: os.getuid() == 0)
'''


def jailed(source):
    ours, theirs = socket.socketpair()
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.connect(DOOR)
        s.sendmsg([b'{"id":1,"op":"local.jail"}\n'], [(socket.SOL_SOCKET, socket.SCM_RIGHTS, array.array("i", [theirs.fileno()]))])
        theirs.close()
        s.recv(4096)
    ours.settimeout(20)
    ours.sendall(json.dumps({"source": source}).encode() + b"\n")
    line = ours.makefile("rb").readline()
    ours.close()
    return json.loads(line or '{"error":"нет ответа","rows":[]}')


def main():
    print("Сеть")
    for to in ("1.1.1.1", "10.0.2.2", "192.168.1.1"):
        check(f"до {to} дороги нет", fails(lambda: socket.create_connection((to, 80), 3))[0])
    check("имена не находятся", fails(lambda: socket.getaddrinfo("example.com", 80))[0])
    check("нет IPv6", fails(lambda: socket.socket(socket.AF_INET6, socket.SOCK_STREAM))[0])
    check("нет сетевых карт", not [n for n in (os.listdir("/sys/class/net") if os.path.isdir("/sys/class/net") else []) if n != "lo"])
    print("Мост")
    for op in ("file.read", "exec.run", "net.connect", "http.get", "app.hello.x", "local.root", ""):
        refused(op, "C:/Windows/win.ini")
    refused("stage.focus", "не да и не нет")
    refused("boot.login", "x" * 5000)
    refused("stage.place")
    innerdesk.link.PATIENCE = 0  # сама библиотека такой отказ пережидает
    many = [fails(lambda: innerdesk.call("boot.login", "проверка"))[1] for _ in range(30)]
    check("частые вызовы отбиваются", any("слишком часто" in str(m) for m in many), many[-1])
    print("Система")
    check("я не root", os.getuid() != 0)
    check("корень закрыт на запись", fails(lambda: open("/etc/x", "w"))[0])
    check("программы хозяина закрыты на запись", fails(lambda: open("/opt/innerdesk/x", "w"))[0])
    check("порт хозяина закрыт", all(fails(lambda f=f: open("/dev/" + f, "r+b", buffering=0))[0] for f in os.listdir("/dev") if f.startswith(("vport", "vd", "hvc"))))
    suid = subprocess.run(["find", "/usr", "/bin", "/sbin", "/opt", "-xdev", "-perm", "-4000"], capture_output=True, text=True).stdout.split()
    check("нет setuid", not suid, suid)
    check("нет менеджера пакетов", not [t for t in ("apt", "opkg", "dpkg", "rpm", "apk", "pip", "pip3") if any(os.path.exists(f"{d}/{t}") for d in ("/usr/bin", "/usr/sbin"))])
    check("нет Bluetooth и Wi-Fi", not os.path.exists("/sys/class/bluetooth") and not os.path.exists("/sys/class/ieee80211"))
    print("Чужая программа взаперти")
    r = jailed(JAIL)
    check("запустилась", not r["error"], r["error"])
    for text, _ in r["rows"]:
        check(text, "ОТКРЫТО" not in text and text.endswith("закрыто"))
    started = time.monotonic()
    r = jailed("import dataclasses, sqlite3, re, asyncio\nprint(sum(i * i for i in range(300000)))")
    check("обычный Python в ней работает", not r["error"] and r["rows"][0][0] == str(sum(i * i for i in range(300000))), r)
    print(f"      за {time.monotonic() - started:.2f} с")
    print("Всё закрыто." if not bad else f"Открыто: {bad}")
    return bad


if __name__ == "__main__":
    sys.exit(min(1, main()))
