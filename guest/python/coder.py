"""Запускает opencode (форк, см. emulator/agent) с моделью хозяина. Настройки: xdg/opencode/opencode.json, свои у игрока в ~/.config/opencode."""
import json
import os
import sys

import innerdesk

REAL = "/usr/bin/opencode"
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + "/xdg/opencode/opencode.json"
# Имя, логотип, промпт и инструменты хозяина. Нет папки: обычный opencode.
HOST = os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + "/share/agent"


def main():
    if not os.path.exists(REAL):
        sys.exit("opencode: в этот образ его не положили")
    with open(BASE, encoding="utf-8") as f:
        config = json.load(f)
    model = config["providers"]["host"]["models"]["host"]
    try:
        who = innerdesk.call("ai.who")
        if who and who.ready:
            # Память у моделей разная: opencode должен знать, когда сжимать разговор.
            model["name"], model["limit"] = who.name, {"context": who.context, "output": min(4000, who.context // 4)}
            # Сам opencode бережёт 16 тысяч токенов: у модели на 32 тысячи пропадает половина памяти.
            config.setdefault("compaction", {}).setdefault("buffer", min(4000, who.context // 4) + who.context // 10)
        else:
            print("Модель пока не запущена: включи её в настройках.", file=sys.stderr)
    except innerdesk.Error as e:
        print(f"Модель не отвечает: {e}", file=sys.stderr)
    # Обновления, список моделей и новости opencode берёт из сети, а её здесь нет.
    env = {**os.environ, "OPENCODE_CONFIG_CONTENT": json.dumps(config, ensure_ascii=False), "OPENCODE_DISABLE_MODELS_FETCH": "1", "OPENCODE_DISABLE_AUTOUPDATE": "1", "COLORTERM": "truecolor"}
    if os.path.isdir(HOST):
        env["OPENCODE_HOST"] = HOST
    env.pop("PYTHONSAFEPATH", None)
    args = sys.argv[1:]
    if not args or args[0].startswith("-") or args[0] == "run" or os.path.isdir(args[0]):
        # Отдельный сервер на одно окно: закрыли окно, и память свободна.
        args = ["run", "--standalone", *args[1:]] if args[:1] == ["run"] else ["--standalone", *args]
    os.execve(REAL, ["opencode", *args], env)


if __name__ == "__main__":
    main()
