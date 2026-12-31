# How it works

```
your program                                        | QEMU (WHPX or KVM), no network card
your scene on your GPU                              | kernel: loopback only, no unused drivers or modules
   |  socket host.sock         socket screen.sock   | Xorg, openbox, lxpanel, pcmanfm (LXDE)
   v                                ^               | boot.py: loading screen and login
innerdesk-bridge (Rust) -- virtio-serial +-- VNC ---+ stage.py: your place, painted in the key colour
   list of calls, types, rates                      | service.py (root): the only one holding the channel
                                                    | worker.py: untrusted scripts in a jail
```

## The translator

The guest paints your place with one exact colour, `RGB(1, 0, 2)`. The host library turns that colour into transparency while it copies the screen, and you draw the result over your scene. Which window is on top, what has focus and what is covered is decided by the real window manager of the guest.

- **background**: your place is the bottom of the desktop. `Stage.Place` is null, you draw to the whole screen.
- **window**: your place is a window with a title. `Stage.Place` is its rectangle and follows it when it is moved. Closing the window returns to background.

The mouse always goes to the guest. If the pixel under the pointer is transparent, it is yours as well (`Stage.Mouse` returns true). Whoever got the press keeps the mouse until the release. The keyboard goes to the guest, and `Stage.Focus` says whether your place has focus and you should listen too.

## Loading

`GuestBoot` mirrors your loading steps to the guest. The boot screen starts as soon as X is up and first shows the kernel log. `Login` asks for a line of text, `Enter` opens the desktop; the boot screen leaves when there is already something to see behind it. If you show the loading yourself, skip `Put` and `Login`: set `Kernel` to get the kernel log, call `Enter` and wait for `Gone`.

## Protocol

Lines of JSON in UTF-8. The host connects to two Unix sockets in the `run` folder: `host.sock` speaks this protocol, `screen.sock` is VNC with raw pixels.

| Who | Line |
| --- | --- |
| guest → host | `{"id": 7, "op": "app.hello", "args": ["world"]}` |
| host → guest | `{"id": 7, "ok": "Hello, world"}` or `{"id": 7, "error": "reason"}` |
| host → guest | `{"event": "tick", "data": 1}` |

Kinds of values: `text:length`, `int`, `bool`, `chat:length` (a list of `{role, content}`), `model:length` (a chat request with tools). `needs` is how many are required, `rate` is calls per second, `burst` is how many may come in a row.

Calls every guest has, answered by the library: `hello`, `boot.look`, `boot.shown`, `boot.login`, `boot.kernel`, `boot.gone`, `stage.place`, `stage.focus` (`bridge/src/base.json`).

Programs inside do not touch the port. They talk to the service at `/run/innerdesk/host.sock` with the same lines; `local.*` calls stay inside: `local.events`, `local.tell`, `local.screen`, `local.jail`.

`local.jail` starts `worker.py` on a socket you pass. The first line is `{"source": "…", "doors": ["app"]}`: each name in `doors` becomes an object of the script, and `app.hello(1)` comes back to you as `{"ask": "app.hello", "args": [1]}` for you to allow or refuse.

The bridge lives as long as its standard input is open. Close it, or crash, and the guest saves its disk and powers off.

## The model

`model.py` listens on `127.0.0.1:8137` inside the guest and turns OpenAI chat requests into `ai.chat` calls, one at a time. While the model thinks it sends comments to keep the stream alive; when the client leaves it calls `ai.stop`. If your program does not allow `ai.chat`, the address answers with an error and nothing else changes.

## Your own desktop

`apps.tar` is unpacked to `/opt/innerdesk` and mounted read-only. `pack.ps1` builds it from layers: `guest`, `translator/guest`, then your `-Overlay`. Usually you replace `python/desk.py`, `xdg/lxpanel` and `xdg/menus`, and add commands to `bin`. No image rebuild is needed. Software that has to be compiled goes into the image itself: `MORE=folder ./system/build.sh`, see the README.

## Numbers from the host on the panel

The guest cannot see the real graphics card or the frame rate of the host program. The `gauge` plugin for lxpanel (`system/package/lxpanel-gauge`, GPL-2.0-or-later) draws any number that your guest code writes to a file. Write three lines to `$XDG_RUNTIME_DIR/gauge/<name>`: a fill from 0 to 1, the text, the tooltip. Replace the file atomically. A file older than 5 seconds shows a dash.

```
Plugin {
    type=gauge
    Config { File=gauge/gpu  Label=GPU  Color=#76B900  Width=76  Command=lxtask }
}
```

In a real panel file each setting stands on its own line.
