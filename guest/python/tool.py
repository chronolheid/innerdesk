"""Команда innerdesk для терминала и скриптов оболочки."""
import json
import sys

import innerdesk

HELP = """innerdesk call app.hello "мир"      вызвать программу хозяина, ответ в JSON
innerdesk events [имя]             поток событий
innerdesk window                   хозяин в окне
innerdesk background               хозяин вместо обоев"""


def value(a):
    try:
        return json.loads(a)
    except ValueError:
        return a


def main(args):
    name, rest = (args[0], args[1:]) if args else ("", [])
    if name == "call" and rest:
        print(json.dumps(innerdesk.call(rest[0], *map(value, rest[1:])), ensure_ascii=False, indent=2))
    elif name == "events":
        for e in innerdesk.events(*rest):
            print(e.name, json.dumps(e.data, ensure_ascii=False), flush=True)
    elif name in ("window", "background"):
        innerdesk.call("local.tell", "stage", {"mode": name})
    else:
        print(HELP, file=sys.stderr if name else sys.stdout)
        return 2 if name else 0
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except innerdesk.Error as e:
        sys.exit(f"innerdesk: {e}")
    except (KeyboardInterrupt, BrokenPipeError):
        sys.exit(130)
