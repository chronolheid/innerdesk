# The agent: a fork of opencode

[opencode](https://github.com/anomalyco/opencode) 2.7.0, MIT, with one addition: the program you embed it in can make it its own. Without the settings below it behaves exactly like the original.

| Setting | What it does |
| --- | --- |
| `OPENCODE_HOST` | A folder of your program with the files below. The `opencode` command of the guest sets it to `share/agent` if your overlay has it |
| `brand.json` | `name` and `short` for the window title, `logo` (`left` and `right`, four rows each), `ask` and `placeholder` (`normal` and `shell`) for the empty prompt, `labels` for the names of agents |
| `system.md` | Replaces the base system prompt. `${OPENCODE_TOOL_GUIDANCE}` in it becomes the notes about the file tools |
| `tools.json` | Your tools: `name`, `description`, `input` (JSON Schema), `command`, `timeout` in seconds. The arguments come to the command as JSON on stdin, its stdout is the answer. A non-zero exit is a refusal, and the model sees stderr as the reason |
| `OPENCODE_INBOX` | A file. Append a JSON line `{"text": "…", "append": false, "submit": true}`, and the text lands in the prompt of the open window |

Tools pass the same permission check as the built-in ones: allow each by its name in `opencode.json`.

`host.patch` holds the changes to the original files, `packages/` the new ones, `build.sh` downloads the sources, checks them and builds. `system/build.sh` calls it by itself.
