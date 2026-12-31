# InnerDesk

**A sealed Linux computer inside your game or app.**
A real kernel, a real LXDE desktop and real Python boot in a few seconds inside your own window. Players and scripts may do anything they like in there: no network, no files of the host, only the calls you allow.

![A Windows program is the wallpaper of a Linux desktop](docs/images/background.png)

*The balls are drawn by an ordinary Windows program on its own GPU. Everything above them is Linux: a terminal, a file manager, a clock written in Python. `hello.py` calls the Windows program through the bridge.*

[Русский](README.ru.md) · [How it works](docs/architecture.md) · [Security](docs/security.md) · MIT

## What it is for

- **Games about hacking and programming**: the computer in the game is a computer.
- **In-game terminals and desktops** where the player writes scripts that act on your world.
- **A micro-sandbox** for code written by people or by an AI: it runs in a guest that has nowhere to go.
- **Teaching tools** that need Linux on a Windows machine without installing Linux.

## What you get

| | |
| --- | --- |
| **A desktop for your players or users** | Linux 6.18, openbox, lxpanel, pcmanfm, a terminal, a text editor, Python 3 with GTK. No package manager, no drivers it does not need |
| **Your program as a program of that desktop** | The *translator* leaves your picture on your own GPU and gives it a place in the guest: the wallpaper, or a window that can be moved, covered and resized. Your frame rate does not go through the emulator |
| **Your loading screen, inside the guest** | The boot screen shows the real kernel log, then your own loading steps, and can ask for a login name |
| **A narrow door instead of a network** | Guest scripts call only the operations you list in a JSON file. Types, lengths and rates are checked by a small Rust bridge outside the guest |
| **A language model, if you have one** | Programs of the guest see an ordinary OpenAI address, the requests go to your program through the same door |

| Your program in a window | The boot screen |
| --- | --- |
| ![The same program as a window among others](docs/images/window.png) | ![Kernel log, loading steps and a login](docs/images/boot.png) |

## Try it

You need Windows 10/11 with *Windows Hypervisor Platform* turned on, or Linux with KVM; [QEMU](https://www.qemu.org/download/), .NET 10 and Rust.

```
git clone https://github.com/chronolheid/innerdesk.git
cd innerdesk

# 1. The system image. Needs any Linux or WSL, 40 GB and about an hour, once.
./system/build.sh                     # -> out/bzImage, out/rootfs.squashfs

# 2. The bridge, the guest programs, and QEMU next to them.
./pack.ps1 -Qemu "C:\Program Files\qemu"

# 3. An ordinary WinForms app that became the wallpaper of a Linux desktop.
dotnet run --project examples/WinForms -- out
```

## Put it into your program

```csharp
var files = GuestFiles.Find(["out"], out var missing);
var guest = new Guest(new(files!, "rules.json", "disk.qcow2", "run", "bridge.log"), Stage.Key);
var boot  = new GuestBoot(guest);          // loading screen and login, optional
var stage = new Stage(guest);              // the translator

guest.Screen.Surface = () => myTexture;    // any BGRA buffer you can lock
guest.Asked = q => guest.Answer(q.Id, "Hello, " + q.Text(0));
boot.Enter();                              // nothing to load: open the desktop
guest.Start();

// every frame
guest.Update(width, height);
DrawMyScene(stage.Place);                  // null: whole screen, otherwise a window
DrawOnTop(myTexture);                      // key colour is already transparent
bool mine = stage.Mouse(x, y, buttons, wheel, (px, py) => myTexture.IsClear(px, py));
```

`rules.json` lists what the guest may ask:

```json
{ "memory": 768, "cores": 2, "cpu": "EPYC-Rome",
  "ops": { "app.hello": { "args": ["text:80"], "needs": 1, "rate": 5 } },
  "events": ["tick"] }
```

Inside the guest:

```python
import innerdesk
print(innerdesk.call("app.hello", "world"))
for e in innerdesk.events("tick"):
    print(e.data)
```

### A model for the guest

Allow these calls and answer them, and every program of the guest gets an OpenAI-compatible address, `http://127.0.0.1:8137/v1`. No agent is included: put your own into the image.

```json
"ai.who":  {},
"ai.chat": { "args": ["model:220000", "int"], "needs": 2, "rate": 2, "burst": 6 },
"ai.stop": { "args": ["int"], "needs": 1, "rate": 2 }
```

- `ai.who` returns `{"ready": true, "name": "My model", "context": 32768}`.
- `ai.chat` gets a chat request with tools and a tag, and returns `{"text": "", "calls": [], "in": 0, "out": 0, "cut": false}`; `calls` is `tool_calls` as the model sent them.
- `ai.stop` with the same tag means nobody waits for that answer any more.

The address and the key of the model never reach the guest. The answer comes whole, not word by word.

### Your own desktop and packages

- Desktop, icons, menu and guest programs are plain files that `pack.ps1 -Overlay yourfolder` lays over `guest/`. The image is not rebuilt.
- More software in the image: `MORE=/path/to/folder ./system/build.sh`. The folder is an ordinary [external tree of Buildroot](https://buildroot.org/downloads/manual/manual.html#outside-br-custom) (`external.desc`, `external.mk`, `Config.in`, `package/`) plus `image.config` with the options to add.

The library is C# without dependencies. Any other language can use the bridge directly: it is one process and two local sockets, see [the protocol](docs/architecture.md#protocol).

## What it does not do

- It does not run Windows programs on Linux. The translator shows the picture of a program that keeps running outside, and passes the mouse and the keyboard to it.
- The guest has no GPU. QEMU on Windows gives none to a guest, so 3D belongs in your program, not in the guest.
- No sound in the guest.
- Tested on Windows 11 with an AMD processor. The KVM path is written but has not been run by the author.

## Parts

| Folder | What it is |
| --- | --- |
| `bridge/` | Rust. Starts QEMU, checks every message against your list |
| `host/` | C#. Screen, keyboard, mouse, channel, boot screen, headless mode |
| `translator/` | C# half and Python half: your program as wallpaper or window |
| `guest/` | What runs inside: the service, the session, the boot screen, the `innerdesk` library, the jail for untrusted scripts |
| `system/` | Buildroot tree for the kernel and the desktop |
| `probe/` | Runs the guest without a window: steps, screenshots, checks |
| `examples/` | A WinForms app with no game engine |

## Checks

```
cargo test --manifest-path bridge/Cargo.toml
dotnet run --project probe -- --image out --rules tests/rules.json --login --do "wait 3; type vega; key enter; wait 6; shot desk.png"
dotnet run --project probe -- --image out --rules tests/rules.json --run check --do "wait 20"
```

The last one tries to break out from the inside: network, host files, other people's processes, unlisted calls.

## License

The code in this repository is MIT. The system image it builds contains Linux, LXDE and other GPL software: whoever gets the image must be able to get its sources. `LEGAL=1 ./system/build.sh` collects them. Details in [NOTICE.md](NOTICE.md).
