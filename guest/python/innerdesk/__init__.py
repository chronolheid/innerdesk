"""Связь программ гостя с программой, внутри которой он работает.

    import innerdesk
    print(innerdesk.call("app.hello", "мир"))
    for e in innerdesk.events("tick"):
        print(e.data)

Какие вызовы есть, решает хозяин: их список лежит у моста, снаружи.
"""
from .link import Error, Link, Record

__all__ = ["call", "events", "Error", "Link", "Record"]
_link = None


def call(name, *args):
    global _link
    if _link is None:
        _link = Link()
    return _link.call(name, *args)


def events(*names):
    with Link() as own:
        yield from own.events(names)
