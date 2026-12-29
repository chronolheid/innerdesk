import { beforeEach, expect, test } from "bun:test"
import { mkdtempSync, writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import path from "node:path"

const dir = mkdtempSync(path.join(tmpdir(), "host-"))
writeFileSync(path.join(dir, "loop.json"), JSON.stringify({ reads: ["look", "read"], same: 2, stale: 8, again: "again", refused: "refused", finish: "finish" }))
writeFileSync(path.join(dir, "tools.json"), JSON.stringify([{ name: "look", description: "", input: {}, command: ["true"] }]))
process.env.OPENCODE_HOST = dir
const { HostLoop } = await import("../src/session/host-loop")

const S = "session"
beforeEach(() => HostLoop.begin(S))

test("research goes on while it brings something new", () => {
  for (let i = 0; i < 500; i++) {
    expect(HostLoop.refuse(S, "read", { path: `f${i}` })).toBeUndefined()
    expect(HostLoop.record(S, "read", { path: `f${i}` }, `line ${i} of the book`)).toBeUndefined()
  }
  expect(HostLoop.over(S)).toBe(false)
})

test("the same call is refused, a change allows it again", () => {
  const same = () => HostLoop.refuse(S, "look", { see: "fleet" }) ?? HostLoop.record(S, "look", { see: "fleet" }, "Scout idle, cargo 5")
  expect([same(), same(), same(), same()]).toEqual([undefined, "again", "again", "refused"])
  HostLoop.record(S, "order", { go: 1 }, "accepted")
  expect(same()).toBe("again")
})

test("changing numbers are not news", () => {
  HostLoop.record(S, "look", { see: "fleet" }, "cargo 5")
  expect(HostLoop.record(S, "look", { see: "fleet" }, "cargo 6")).toBe("again")
})

test("longer and longer questions with the same empty answer end the search", () => {
  let query = "mail", calls = 0
  while (!HostLoop.over(S) && calls < 100) {
    HostLoop.record(S, "look", { query }, `no page about «${query}»`)
    query += " more"
    calls++
  }
  expect(calls).toBe(9)
})

test("a new message and compaction", () => {
  for (let i = 0; i < 9; i++) HostLoop.refuse(S, "look", {}) ?? HostLoop.record(S, "look", {}, "nothing")
  expect(HostLoop.over(S)).toBe(true)
  HostLoop.forget(S)
  expect(HostLoop.refuse(S, "look", {})).toBeUndefined()
  expect(HostLoop.over(S)).toBe(true)
  HostLoop.begin(S)
  expect(HostLoop.over(S)).toBe(false)
})

test("writing different code is work, waiting is allowed for a while", () => {
  for (let i = 0; i < 50; i++) HostLoop.record(S, "edit", { text: `${i}` }, "edited")
  expect(HostLoop.over(S)).toBe(false)
  for (let i = 0; i < 20; i++) HostLoop.record(S, "shell", { command: "sleep 5; state" }, "waiting")
  expect(HostLoop.over(S)).toBe(false)
  for (let i = 0; i < 10; i++) HostLoop.record(S, "shell", { command: "sleep 5; state" }, "waiting")
  expect(HostLoop.over(S)).toBe(true)
})
