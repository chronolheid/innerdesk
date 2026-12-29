export * as HostLoop from "./host-loop.js"

// Keeps an agent from walking in circles without limiting how long it may work. It counts novelty, not steps: a call that
// brings lines the turn has not seen yet costs nothing, a call that brings nothing new does. The same call without a change
// in between is refused, and after a run of empty calls the model has to answer with what it has learned.
// Settings and texts come from the host (loop.json). Without them nothing here acts.

import { Host } from "@opencode/util/host"

interface Turn {
  /** Lines the model was shown since the user's last message. */
  readonly seen: Set<string>
  /** How many times in a row each call brought nothing new. */
  readonly calls: Map<string, number>
  readonly made: Set<string>
  stale: number
}

const WRITES = new Set(["edit", "write", "patch"])
/** A command may wait for something or work silently, so it takes three of them to count as one empty look. */
const COMMAND = 1 / 3
const MAX_TURNS = 100
const turns = new Map<string, Turn>()

const turnOf = (sessionID: string) => {
  const known = turns.get(sessionID)
  if (known) return known
  const turn: Turn = { seen: new Set(), calls: new Map(), made: new Set(), stale: 0 }
  turns.set(sessionID, turn)
  if (turns.size > MAX_TURNS) turns.delete(turns.keys().next().value!)
  return turn
}

const stable = (value: unknown): unknown =>
  Array.isArray(value)
    ? value.map(stable)
    : value !== null && typeof value === "object"
      ? Object.fromEntries(
          Object.entries(value)
            .sort(([a], [b]) => (a < b ? -1 : 1))
            .map(([key, item]) => [key, stable(item)]),
        )
      : typeof value === "string"
        ? value.trim()
        : value

const keyOf = (tool: string, input: unknown) => `${tool} ${JSON.stringify(stable(input))}`

/** The user wrote something: the count starts over. */
export function begin(sessionID: string) {
  turns.delete(sessionID)
}

/** The context was compacted: the model may read again what it no longer sees. That it learns nothing new still counts. */
export function forget(sessionID: string) {
  turns.get(sessionID)?.calls.clear()
}

/** Before a call. Returns the reason when the call would only repeat itself. */
export function refuse(sessionID: string, tool: string, input: unknown): string | undefined {
  const rules = Host.loop
  if (!rules?.reads.includes(tool)) return undefined
  const turn = turnOf(sessionID)
  if ((turn.calls.get(keyOf(tool, input)) ?? 0) < rules.same) return undefined
  turn.stale++
  return rules.refused
}

/** After a call. Returns a note for the model when the answer held nothing new. */
export function record(sessionID: string, tool: string, input: unknown, text: string, ok = true): string | undefined {
  const rules = Host.loop
  if (!rules || text === rules.refused) return undefined
  const turn = turnOf(sessionID)
  const key = keyOf(tool, input)
  const first = !turn.made.has(key)
  turn.made.add(key)
  // Numbers in a live world change by themselves: a cargo of 12 instead of 11 is not news.
  const live = Host.tools.some((item) => item.name === tool)
  const words = Object.values((input ?? {}) as object).filter((item): item is string => typeof item === "string" && item.length > 1)
  let fresh = false
  for (const raw of text.split("\n")) {
    const line = (live ? raw.replace(/\d+/g, "#") : raw).trim()
    if (line.length < 3) continue
    // An answer that quotes the question looks new each time, so the line is also compared without the question.
    const bare = words.reduce((rest, word) => rest.replaceAll(live ? word.replace(/\d+/g, "#") : word, ""), line)
    if (!turn.seen.has(line) && !turn.seen.has(bare)) fresh = true
    turn.seen.add(line)
    turn.seen.add(bare)
  }
  if (ok && !rules.reads.includes(tool)) turn.calls.clear()
  if (fresh || (ok && first && WRITES.has(tool))) {
    turn.stale = 0
    turn.calls.delete(key)
    return undefined
  }
  turn.stale += tool === "shell" ? COMMAND : 1
  turn.calls.set(key, (turn.calls.get(key) ?? 0) + 1)
  return tool === "shell" ? undefined : rules.again
}

/** Too long without anything new: the next step is the answer. */
export function over(sessionID: string) {
  return Host.loop !== undefined && (turns.get(sessionID)?.stale ?? 0) >= Host.loop.stale - 1e-6
}
