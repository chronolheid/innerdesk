"""Шлюз к модели хозяина: обычный адрес OpenAI внутри гостя, http://127.0.0.1:8137/v1.

Любая программа, которая умеет OpenAI, работает с ним без правок: агенты для кода, скрипты. Сети у гостя нет, петля lo живёт
только внутри него. Запрос идёт строкой через службу и мост в вызов ai.chat, а какой модели его отдать, решает хозяин.
"""
import http.server
import itertools
import json
import queue
import select
import socket
import threading
import time

from innerdesk.link import Error, Link

PORT, MOST, NAME = 8137, 220_000, "host"
_tag = itertools.count(int(time.time()) % 1_000_000 * 1000)
_one = threading.Lock()  # модель одна: второй вопрос ждёт первого


def plain(q):
    """Из запроса остаётся то, что мост пропустит: переписка, инструменты и пределы."""
    out = {"messages": []}
    for m in q.get("messages") or []:
        text = m.get("content")
        if isinstance(text, list):
            text = "\n".join(p.get("text", "") for p in text if p.get("type") == "text")
        one = {"role": "system" if m.get("role") == "developer" else m.get("role"), "content": text or ""}
        for k in ("tool_calls", "tool_call_id"):
            if m.get(k):
                one[k] = m[k]
        out["messages"].append(one)
    if q.get("tools"):
        out["tools"] = [t for t in q["tools"] if t.get("type") == "function"]
    if isinstance(q.get("tool_choice"), str):
        out["tool_choice"] = q["tool_choice"]
    if isinstance(q.get("temperature"), (int, float)):
        out["temperature"] = q["temperature"]
    most = q.get("max_completion_tokens") or q.get("max_tokens")
    if isinstance(most, int):
        out["max_tokens"] = most
    return out


class Door(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_):
        pass

    def reply(self, code, body):
        data = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def refuse(self, code, why):
        self.reply(code, {"error": {"message": why, "type": "host"}})

    def do_GET(self):
        if self.path.rstrip("/") == "/v1/models":
            return self.reply(200, {"object": "list", "data": [{"id": NAME, "object": "model", "owned_by": "host"}]})
        self.refuse(404, "нет такого адреса")

    def gone(self):
        """Спросивший ушёл: ответ никому не нужен."""
        if not select.select([self.connection], [], [], 0)[0]:
            return False
        try:
            return self.connection.recv(1, socket.MSG_PEEK) == b""
        except OSError:
            return True

    def do_POST(self):
        size = int(self.headers.get("Content-Length") or 0)
        if self.path.rstrip("/") != "/v1/chat/completions":
            return self.refuse(404, "нет такого адреса")
        # Страница из чужой программы сюда не попадёт: только JSON.
        if not 0 < size <= 4 * MOST or "json" not in (self.headers.get("Content-Type") or ""):
            self.close_connection = True
            return self.refuse(413, "запрос пустой или слишком большой")
        try:
            q = json.loads(self.rfile.read(size))
            ask = plain(q)
        except (ValueError, AttributeError, TypeError):
            return self.refuse(400, "это не запрос OpenAI")
        stream, got, tag, left = bool(q.get("stream")), queue.Queue(), next(_tag), threading.Event()
        threading.Thread(target=self.think, args=(ask, tag, got, left), daemon=True).start()
        head = {"id": f"chat-{tag}", "created": int(time.time()), "model": NAME}
        if stream:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
        beat = time.monotonic()
        while True:
            try:
                answer = got.get(timeout=0.25)
                break
            except queue.Empty:
                if self.gone():
                    left.set()
                    return self.stop(tag)
                if stream and time.monotonic() - beat > 5:
                    beat = time.monotonic()
                    self.wfile.write(b": the model is thinking\n\n")
        if isinstance(answer, Error):
            if not stream:
                return self.refuse(503, str(answer))
            return self.event({"error": {"message": str(answer), "type": "host"}})
        calls = [{"id": c["id"], "type": "function", "function": {"name": c["function"]["name"], "arguments": c["function"]["arguments"]}} for c in answer.get("calls") or []]
        end = "tool_calls" if calls else "length" if answer.get("cut") else "stop"
        used = {"prompt_tokens": answer.get("in", 0), "completion_tokens": answer.get("out", 0), "total_tokens": answer.get("in", 0) + answer.get("out", 0)}
        text = {"role": "assistant", "content": answer.get("text") or ("" if not calls else None)}
        if not stream:
            return self.reply(200, {**head, "object": "chat.completion", "choices": [{"index": 0, "message": {**text, **({"tool_calls": calls} if calls else {})}, "finish_reason": end}], "usage": used})
        head["object"] = "chat.completion.chunk"
        self.event({**head, "choices": [{"index": 0, "delta": {**text, **({"tool_calls": [{"index": i, **c} for i, c in enumerate(calls)]} if calls else {})}, "finish_reason": None}]})
        self.event({**head, "choices": [{"index": 0, "delta": {}, "finish_reason": end}]})
        self.event({**head, "choices": [], "usage": used})
        self.wfile.write(b"data: [DONE]\n\n")

    def event(self, body):
        self.wfile.write(b"data: " + json.dumps(body, ensure_ascii=False).encode() + b"\n\n")

    @staticmethod
    def think(ask, tag, got, left):
        try:
            with _one:
                # Пока ждали своей очереди, вопрос отменили: модель им не занимаем.
                if left.is_set():
                    return
                with Link(timeout=1800) as link:
                    got.put(link.call("ai.chat", ask, tag) or Error("хозяин не ответил"))
        except Error as e:
            got.put(e)

    @staticmethod
    def stop(tag):
        try:
            with Link(timeout=10) as link:
                link.call("ai.stop", tag)
        except Error:
            pass


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, *_):
        """Оборванная связь: обычное дело, в журнале не нужна."""


if __name__ == "__main__":
    Server(("127.0.0.1", PORT), Door).serve_forever()
