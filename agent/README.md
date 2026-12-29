# The agent: a fork of opencode

[opencode](https://github.com/anomalyco/opencode) 2.7.0, MIT, with one addition: the program you embed it in can make it its own. Without the settings below it behaves exactly like the original.

| Setting | What it does |
| --- | --- |
| `OPENCODE_HOST` | A folder of your program with the files below. The `opencode` command of the guest sets it to `share/agent` if your overlay has it |
| `brand.json` | `name` and `short` for the window title, `logo` (`left` and `right`, four rows each), `ask` and `placeholder` (`normal` and `shell`) for the empty prompt, `labels` for the names of agents |
| `system.md` | Replaces the base system prompt. `${OPENCODE_TOOL_GUIDANCE}` in it becomes the notes about the file tools |
| `tools.json` | Your tools: `name`, `description`, `input` (JSON Schema), `command`, `timeout` in seconds, `plan`: arguments forced in Plan mode, such as a dry run. The arguments come to the command as JSON on stdin, its stdout is the answer. A non-zero exit is a refusal, and the model sees stderr as the reason |
| `plan.md` | Replaces the instructions of Plan mode. `${PLAN_DIRECTORY}` is the only folder it may write to |
| `loop.json` | Stops an agent that walks in circles, see below |
| `OPENCODE_INBOX` | A file. Append a JSON line `{"text": "…", "append": false, "submit": true}`, and the text lands in the prompt of the open window |

## Circles

Small models like to ask the same thing again, in the same words or in slightly longer ones. A step limit would also cut off honest research, so the fork counts novelty instead: a call that brings lines the turn has not seen costs nothing, however many there are. The rest is set in `loop.json`:

| Field | What it does |
| --- | --- |
| `reads` | Tools that only look. The same call is refused once it brought nothing new `same` times, until something else changes |
| `same`, `stale` | After `stale` calls in a row without anything new the tools are taken away for one step, and the model has to answer |
| `again`, `refused`, `finish` | What the model is told in each case |

Numbers in the answers of your tools are ignored when comparing, and so is the question quoted in an answer. Different edits always count as work; a shell command without new output counts as a third of an empty call. A new message from the user starts the count over.

Tools pass the same permission check as the built-in ones: allow each by its name in `opencode.json`.

`host.patch` holds the changes to the original files, `packages/` the new ones, `build.sh` downloads the sources, checks them and builds. `system/build.sh` calls it by itself.
