import { readFileSync, renameSync, unlinkSync } from "node:fs"
import { Host } from "@opencode/util/host"
import { onCleanup } from "solid-js"
import type { PromptRef } from "./component/prompt"

interface Letter {
  readonly text: string
  /** Add to what is already typed instead of replacing it. */
  readonly append?: boolean
  readonly submit?: boolean
}

function take(file: string) {
  try {
    renameSync(file, file + ".read")
    const text = readFileSync(file + ".read", "utf8")
    unlinkSync(file + ".read")
    return text.split("\n").flatMap((line) => {
      try {
        const letter = JSON.parse(line) as Letter
        return typeof letter?.text === "string" ? [letter] : []
      } catch {
        return []
      }
    })
  } catch {
    return []
  }
}

/** Text from the host program: JSON lines in the OPENCODE_INBOX file go into the prompt of this window. */
export function useHostInbox(prompt: () => PromptRef | undefined, ready: () => boolean) {
  const file = Host.inbox
  if (!file) return
  const timer = setInterval(() => {
    const ref = prompt()
    if (!ref || !ready()) return
    for (const letter of take(file)) {
      const old = letter.append ? ref.current.text : ""
      ref.set({ text: old && !old.endsWith(" ") ? `${old} ${letter.text}` : old + letter.text, files: [], agents: [], pasted: [] })
      if (letter.submit) ref.submit()
      else ref.focus()
    }
  }, 250)
  onCleanup(() => clearInterval(timer))
}
