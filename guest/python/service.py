"""Служба InnerDesk: единственная, кто держит канал к программе снаружи.

Работает от root и делает четыре вещи: поднимает экран и сеанс пользователя, раздаёт вызовы хозяина программам гостя
через /run/innerdesk/host.sock, запирает чужие программы, выключает машину.
Решает не она: каждый вызов проверяет мост снаружи, а смысл просьбы проверяет сама программа.
"""
import array
import ctypes
import fcntl
import glob
import grp
import json
import os
import pwd
import resource
import selectors
import signal
import socket
import struct
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
RUN = "/run/innerdesk"
DOOR = RUN + "/host.sock"
MAX_LINE = 512 * 1024
MAX_QUEUE = 24 * 1024 * 1024
PLAYER = pwd.getpwnam("player")
libc = ctypes.CDLL(None, use_errno=True)


def say(*text):
    print("innerdesk:", *text, flush=True)


class Peer:
    """Один собеседник: программа на сокете или сам хозяин на virtio-serial."""

    def __init__(self, fd, sock=None):
        self.fd, self.sock = fd, sock
        self.inbox, self.outbox = bytearray(), bytearray()
        self.events = False
        self.fds = []
        self.waiting = 0


class Service:
    def __init__(self):
        self.poll = selectors.DefaultSelector()
        self.host = None
        self.peers = {}
        self.asked = {}  # номер в канале -> (программа, её номер)
        self.next = 1
        self.children = {}
        self.jailed = set()
        self.screen = (1280, 720)
        self.stopping = False
        self.falls = []
        self.state = None

    # --- Канал ---

    def port(self):
        root = "/sys/class/virtio-ports"
        for _ in range(100):
            for name in os.listdir(root) if os.path.isdir(root) else []:
                with open(f"{root}/{name}/name") as f:
                    if f.read().strip() == "innerdesk.host":
                        return "/dev/" + name
            time.sleep(0.05)
        raise RuntimeError("канал к хозяину не найден")

    def send(self, peer, message):
        data = json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode() + b"\n"
        if len(peer.outbox) + len(data) > MAX_QUEUE:
            # Кто не читает, того отключаем: память общая.
            if peer is not self.host:
                self.drop(peer)
            return
        peer.outbox += data
        self.flush(peer)

    def flush(self, peer):
        while peer.outbox:
            try:
                n = os.write(peer.fd, peer.outbox[:65536])
            except BlockingIOError:
                break
            except OSError:
                if peer is not self.host:
                    self.drop(peer)
                return
            del peer.outbox[:n]
        want = selectors.EVENT_READ | (selectors.EVENT_WRITE if peer.outbox else 0)
        try:
            self.poll.modify(peer.fd, want, peer)
        except KeyError:
            pass

    def ask(self, op, args, then):
        """Вопрос хозяину. then: программа и её номер или своя функция."""
        n = self.next
        self.next += 1
        self.asked[n] = then
        self.send(self.host, {"id": n, "op": op, "args": args})

    def from_host(self, m):
        if "event" in m:
            self.event(m["event"], m.get("data"))
            return
        then = self.asked.pop(m.get("id"), None)
        if callable(then):
            then(m)
        elif then:
            peer, number = then
            peer.waiting -= 1
            if peer.fd in self.peers:
                self.send(peer, {"id": number, **({"error": m["error"]} if "error" in m else {"ok": m.get("ok")})})

    def event(self, name, data):
        if name == "halt":
            self.halt()
            return
        if name == "state":
            self.state = data
        for peer in list(self.peers.values()):
            if peer.events:
                self.send(peer, {"event": name, "data": data})

    # --- Программы ---

    def welcome(self, door):
        sock, _ = door.accept()
        _, uid, _ = struct.unpack("3i", sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        if uid not in (0, PLAYER.pw_uid) or len(self.peers) >= 200:
            sock.close()
            return
        sock.setblocking(False)
        peer = Peer(sock.fileno(), sock)
        self.peers[peer.fd] = peer
        self.poll.register(peer.fd, selectors.EVENT_READ, peer)

    def drop(self, peer):
        if self.peers.pop(peer.fd, None) is None:
            return
        self.poll.unregister(peer.fd)
        for fd in peer.fds:
            os.close(fd)
        peer.sock.close()

    def hear(self, peer):
        if peer is self.host:
            try:
                data = os.read(peer.fd, 1 << 16)
            except BlockingIOError:
                return
            if not data:
                # Игра отключилась от канала: ждём, пока появится снова.
                time.sleep(0.05)
                return
        else:
            try:
                data, extra, _, _ = peer.sock.recvmsg(1 << 16, socket.CMSG_SPACE(4))
            except BlockingIOError:
                return
            except OSError:
                self.drop(peer)
                return
            for level, kind, raw in extra:
                if (level, kind) == (socket.SOL_SOCKET, socket.SCM_RIGHTS):
                    got = array.array("i")
                    got.frombytes(raw[: len(raw) - len(raw) % 4])
                    peer.fds += list(got)
            if not data:
                self.drop(peer)
                return
        peer.inbox += data
        while (end := peer.inbox.find(b"\n")) >= 0:
            line = bytes(peer.inbox[:end])
            del peer.inbox[: end + 1]
            try:
                m = json.loads(line)
            except (ValueError, RecursionError):
                continue
            if not isinstance(m, dict):
                continue
            if peer is self.host:
                self.from_host(m)
            else:
                self.from_program(peer, m)
                if peer.fd not in self.peers:
                    return
        if peer is not self.host and len(peer.inbox) > MAX_LINE:
            self.drop(peer)

    def from_program(self, peer, m):
        number, op, args = m.get("id"), m.get("op"), m.get("args") or []
        if not isinstance(op, str) or not isinstance(args, list):
            return
        reply = lambda ok=None: self.send(peer, {"id": number, "ok": ok})
        if op == "local.events":
            peer.events = True
            reply()
            if self.state is not None:
                self.send(peer, {"event": "state", "data": self.state})
        elif op == "local.tell" and args and args[0] in ("open", "toast", "stage"):
            # Команды сеанса самому себе: открыть окно, показать сообщение, перенести хозяина в окно.
            self.event(args[0], args[1] if len(args) > 1 else None)
            reply()
        elif op == "local.screen":
            reply(list(self.screen))
        elif op == "local.jail":
            fd = peer.fds.pop(0) if peer.fds else None
            if fd is None or len(self.jailed) >= 24:
                if fd is not None:
                    os.close(fd)
                self.send(peer, {"id": number, "error": "слишком много программ сразу"})
                return
            self.jail(fd)
            os.close(fd)
            reply()
        elif op == "local.halt":
            reply()
            self.halt()
        elif peer.waiting >= 32 or len(self.asked) >= 60:
            self.send(peer, {"id": number, "error": "слишком много вопросов сразу"})
        else:
            peer.waiting += 1
            self.ask(op, args, (peer, number))

    # --- Запертые программы ---

    def jail(self, fd):
        """Программа со своим номером пользователя, без экрана, без файлов пользователя, без канала. Наружу ведёт только fd."""
        uid = 20000 + self.next % 40000
        self.next += 1
        pid = os.fork()
        if pid:
            self.jailed.add(pid)
            return
        try:
            # В копии службы открыты её каналы: первым делом закрываем их.
            keep = os.dup2(fd, 3)
            null = os.open("/dev/null", os.O_RDWR)
            for out in (0, 1, 2):
                os.dup2(null, out)
            os.closerange(4, 65536)
            signal.set_wakeup_fd(-1)
            os.unshare(os.CLONE_NEWNS | os.CLONE_NEWIPC | os.CLONE_NEWPID | os.CLONE_NEWUTS | os.CLONE_NEWNET)
            inner = os.fork()
            if inner:
                os.close(keep)
                os.waitpid(inner, 0)
                os._exit(0)
            mount = lambda *a: libc.mount(*[x.encode() if isinstance(x, str) else x for x in a]) and self.fail("mount")
            mount("none", "/", None, 0x44000, None)  # MS_REC | MS_PRIVATE
            for place in ("/run", "/data", "/home", "/tmp", "/dev/shm", "/sys"):
                mount("tmpfs", place, "tmpfs", 0x2 | 0x4 | 0x8 | 0x1, "size=4k,mode=755")
            mount("proc", "/proc", "proc", 0x2 | 0x4 | 0x8, "hidepid=2")
            for kind, most in ((resource.RLIMIT_AS, 384 << 20), (resource.RLIMIT_NPROC, 4), (resource.RLIMIT_NOFILE, 32), (resource.RLIMIT_FSIZE, 0), (resource.RLIMIT_CORE, 0)):
                resource.setrlimit(kind, (most, most))
            os.nice(5)
            os.chdir("/")
            os.setgroups([])
            os.setresgid(uid, uid, uid)
            os.setresuid(uid, uid, uid)
            if libc.prctl(38, 1, 0, 0, 0):  # NO_NEW_PRIVS
                self.fail("prctl")
            os.execve("/usr/bin/python3", ["python3", "-I", "-S", HERE + "/worker.py"], {"PATH": "/usr/bin", "LANG": "C.UTF-8", "TZ": os.environ.get("TZ", "UTC0")})
        except BaseException as e:
            try:
                os.write(3, json.dumps({"done": [], "rows": [], "error": f"программа не заперта: {e!r}"}, ensure_ascii=False).encode() + b"\n")
            finally:
                os._exit(1)

    @staticmethod
    def fail(what):
        raise OSError(ctypes.get_errno(), what)

    # --- Экран и сеанс ---

    def spawn(self, name, args, player=False, env=None):
        def become():
            os.setsid()
            if player:
                os.initgroups(PLAYER.pw_name, PLAYER.pw_gid)
                os.setgid(PLAYER.pw_gid)
                os.setuid(PLAYER.pw_uid)
        p = subprocess.Popen(args, preexec_fn=become, env={**os.environ, **(env or {})}, cwd=PLAYER.pw_dir if player else "/", stdin=subprocess.DEVNULL)
        self.children[p.pid] = name
        return p

    def desk(self):
        if self.stopping:
            return
        for lock in ("/tmp/.X0-lock", "/tmp/.X11-unix/X0"):
            if os.path.exists(lock):
                os.unlink(lock)
        os.makedirs("/tmp/.X11-unix", mode=0o1777, exist_ok=True)
        cookie, auth = os.urandom(16), RUN + "/xauth"
        part = lambda b: struct.pack(">H", len(b)) + b
        with open(auth, "wb") as f:
            f.write(struct.pack(">H", 0xFFFF) + part(b"") + part(b"") + part(b"MIT-MAGIC-COOKIE-1") + part(cookie))
        os.chmod(auth, 0o640)
        os.chown(auth, 0, PLAYER.pw_gid)
        # Мышь QEMU под именем, которому GTK верит: xdg/xorg/mouse.conf. Нет мыши: X найдёт устройства сам.
        config = "/run/xorg"
        os.makedirs(config, 0o755, exist_ok=True)
        mouse = [n.split("/")[4] for n in glob.glob("/sys/class/input/event*/device/name") if "Tablet" in open(n).read()]
        for name in ("screen.conf", "mouse.conf") if mouse else ():
            with open(f"{os.path.dirname(HERE)}/xdg/xorg/{name}") as f, open(f"{config}/{name}", "w") as to:
                to.write(f.read().replace("@MOUSE@", "/dev/input/" + mouse[0]))
        self.spawn("xorg", ["Xorg", ":0", "-configdir", config, "vt1", "-nolisten", "tcp", "-nolisten", "local", "-noreset", "-auth", auth, "-logfile", "/tmp/xorg.log", "-novtswitch", "-quiet"])
        for _ in range(400):
            if os.path.exists("/tmp/.X11-unix/X0"):
                break
            time.sleep(0.02)
        home = PLAYER.pw_dir
        box = f"/run/user/{PLAYER.pw_uid}"
        os.makedirs(box, mode=0o700, exist_ok=True)
        os.chown(box, PLAYER.pw_uid, PLAYER.pw_gid)
        env = {
            "DISPLAY": ":0", "XAUTHORITY": auth, "HOME": home, "USER": "player", "LOGNAME": "player", "SHELL": "/bin/sh", "LANG": "ru_RU.UTF-8", "XDG_RUNTIME_DIR": box,
            "PATH": "/opt/innerdesk/bin:/usr/bin:/usr/sbin:/bin:/sbin", "PYTHONPATH": "/opt/innerdesk/python", "XDG_CURRENT_DESKTOP": "LXDE", "XDG_MENU_PREFIX": "lxde-",
            "XDG_CONFIG_DIRS": f"{RUN}/xdg:/opt/innerdesk/xdg:/etc/xdg", "XDG_DATA_DIRS": "/opt/innerdesk/share:/usr/share", "NO_AT_BRIDGE": "1", "GDK_BACKEND": "x11", "XCURSOR_THEME": "Adwaita", "XCURSOR_SIZE": "24", "LIBGL_ALWAYS_SOFTWARE": "1",
        }
        test = next((w.removeprefix("innerdesk.run=") for w in open("/proc/cmdline").read().split() if w.startswith("innerdesk.run=")), "")
        if test.isidentifier():
            p = self.spawn(test, ["python3", f"{HERE}/{test}.py"], True, env)
            self.children.pop(p.pid)
            self.jailed.add(p.pid)
        self.spawn("session", ["dbus-run-session", "--", "python3", HERE + "/session.py"], True, env)

    @staticmethod
    def kernel_log():
        """Журнал ядра для экрана загрузки: самому пользователю dmesg закрыт."""
        text = subprocess.run(["dmesg"], capture_output=True, text=True, errors="replace").stdout
        with open(RUN + "/dmesg", "w") as f:
            f.write(text[-60000:])
        os.chmod(RUN + "/dmesg", 0o644)

    def reap(self):
        while True:
            try:
                pid, code = os.waitpid(-1, os.WNOHANG)
            except ChildProcessError:
                return
            if pid == 0:
                return
            self.jailed.discard(pid)
            name = self.children.pop(pid, None)
            if name is None or self.stopping:
                continue
            say(f"{name} закрылся, код {os.waitstatus_to_exitcode(code)}")
            now = time.monotonic()
            self.falls = [t for t in self.falls if now - t < 30] + [now]
            if len(self.falls) > 6:
                say("стол падает снова и снова, пауза")
                time.sleep(10)
            for other in list(self.children):
                try:
                    os.killpg(other, signal.SIGTERM)
                except ProcessLookupError:
                    pass
            if not self.children:
                self.desk()

    def halt(self):
        if self.stopping:
            return
        self.stopping = True
        say("выключаюсь")
        for number in (signal.SIGTERM, signal.SIGKILL):
            for pid in list(self.children) + list(self.jailed):
                for kill in (os.killpg, os.kill):
                    try:
                        kill(pid, number)
                    except ProcessLookupError:
                        pass
            until = time.monotonic() + 1
            while self.children and time.monotonic() < until:
                try:
                    pid, _ = os.waitpid(-1, os.WNOHANG)
                    self.children.pop(pid, None)
                    if pid:
                        continue
                except ChildProcessError:
                    break
                time.sleep(0.02)
        # Окна живут в своих группах процессов. Пока кто-то держит файл на запись, диск не закрыть.
        for number in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.kill(-1, number)
            except ProcessLookupError:
                break
            time.sleep(0.15)
        os.sync()
        subprocess.run(["mount", "-o", "remount,ro", "/data"], check=False)
        os.sync()
        subprocess.run(["poweroff", "-f"], check=False)

    @staticmethod
    def loop():
        """Поднимает lo: программы гостя говорят по 127.0.0.1 друг с другом. Другой сети нет."""
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
            try:
                fcntl.ioctl(s, 0x8914, struct.pack("16sh14x", b"lo", 1))  # SIOCSIFFLAGS, IFF_UP
            except OSError as e:
                say("петля не поднялась:", e)

    def run(self):
        os.makedirs(RUN, mode=0o755, exist_ok=True)
        zone = next((int(w.split("=")[1]) for w in open("/proc/cmdline").read().split() if w.startswith("innerdesk.zone=")), 0)
        # В записи POSIX знак обратный: UTC+3 это -3.
        os.environ["TZ"] = f"<{'+' if zone >= 0 else '-'}{abs(zone) // 60:02}{abs(zone) % 60 or '':02}>{'-' if zone >= 0 else ''}{abs(zone) // 60}:{abs(zone) % 60:02}" if zone else "UTC0"
        time.tzset()
        fd = os.open(self.port(), os.O_RDWR | os.O_NONBLOCK | os.O_CLOEXEC)
        self.host = Peer(fd)
        self.poll.register(fd, selectors.EVENT_READ, self.host)
        if os.path.exists(DOOR):
            os.unlink(DOOR)
        door = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        door.bind(DOOR)
        os.chown(DOOR, 0, PLAYER.pw_gid)
        os.chmod(DOOR, 0o660)
        door.listen(32)
        door.setblocking(False)
        self.poll.register(door, selectors.EVENT_READ, None)
        # Пустая строка отделяет наш первый вопрос от того, что осталось в канале после падения.
        self.host.outbox += b"\n"

        def met(m):
            size = m.get("ok") or {}
            self.screen = (size.get("w") or 1280, size.get("h") or 720)
        self.loop()
        self.kernel_log()
        self.desk()
        self.ask("hello", [], met)
        while True:
            for key, mask in self.poll.select(0.25):
                if key.data is None:
                    self.welcome(door)
                    continue
                if mask & selectors.EVENT_WRITE:
                    self.flush(key.data)
                if mask & selectors.EVENT_READ and (key.data is self.host or key.fd in self.peers):
                    self.hear(key.data)
            self.reap()


if __name__ == "__main__":
    Service().run()
