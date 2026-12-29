export * as Host from "./host.js"

// The program this copy is built into. OPENCODE_HOST names a folder with optional files:
//   brand.json  name, logo, example prompts
//   system.md   replaces the base system prompt; ${OPENCODE_TOOL_GUIDANCE} still works in it
//   plan.md     replaces the instructions of Plan mode; ${PLAN_DIRECTORY} is where it may write
//   loop.json   stops an agent that walks in circles, see core/src/session/host-loop.ts
//   tools.json  tools of the host, each one a command: arguments as JSON on stdin, the answer on stdout
// OPENCODE_INBOX names a file through which the host puts text into the prompt of an open window.
// Without them this is plain opencode.

import { readFileSync } from "node:fs"
import path from "node:path"

export interface Brand {
  readonly name: string
  /** Before the session title in the terminal title. */
  readonly short: string
  /** Four rows each. `_`, `^`, `~` and `,` are shadow marks, see component/logo.tsx. */
  readonly logo?: { readonly left: string[]; readonly right: string[] }
  /** Before the example prompt. */
  readonly ask?: string
  /** Shown instead of a capitalized id, such as build or plan. */
  readonly labels?: Readonly<Record<string, string>>
  readonly placeholder?: { readonly normal: string[]; readonly shell: string[] }
}

export interface Tool {
  readonly name: string
  readonly description: string
  /** JSON Schema of an object. */
  readonly input: Record<string, unknown>
  readonly command: string[]
  /** Seconds. */
  readonly timeout?: number
  /** Arguments forced in Plan mode, such as a dry run. */
  readonly plan?: Record<string, unknown>
}

export interface Loop {
  /** Tools that only look. The same call without a change in between is refused after `same` empty answers. */
  readonly reads: string[]
  readonly same: number
  /** After this many calls in a row without anything new the model has to answer. */
  readonly stale: number
  /** Added to an answer that held nothing new. */
  readonly again: string
  /** Instead of a refused call. */
  readonly refused: string
  /** The last message before the forced answer. */
  readonly finish: string
}

function read(name: string) {
  if (!process.env.OPENCODE_HOST) return undefined
  try {
    return readFileSync(path.join(process.env.OPENCODE_HOST, name), "utf8")
  } catch {
    return undefined
  }
}

function json<T>(name: string, empty: T): T {
  const text = read(name)
  if (!text) return empty
  try {
    return JSON.parse(text) as T
  } catch (error) {
    console.error(`${name}: ${error}`)
    return empty
  }
}

export const brand: Brand = { name: "OpenCode", short: "OC", ...json<Partial<Brand>>("brand.json", {}) }
export const system = read("system.md")
export const plan = read("plan.md")
export const loop = json<Loop | undefined>("loop.json", undefined)
export const tools = json<Tool[]>("tools.json", [])
export const inbox = process.env.OPENCODE_INBOX
