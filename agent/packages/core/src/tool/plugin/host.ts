export * as HostTools from "./host.js"

import { spawn } from "node:child_process"
import { ToolFailure } from "@opencode/ai/effect"
import type { Context } from "@opencode/plugin/effect/plugin"
import { Host } from "@opencode/util/host"
import { Effect, type JsonSchema } from "effect"
import { Permission } from "../../permission.js"
import { HostLoop } from "../../session/host-loop.js"
import { normalizeContent } from "../runtime.js"

const MAX = 60_000

/** Runs the command of a host tool: arguments go to stdin as JSON, stdout is the answer, a non-zero exit is a refusal. */
export function run(tool: Host.Tool, input: unknown, signal?: AbortSignal) {
  return new Promise<string>((resolve, reject) => {
    const child = spawn(tool.command[0]!, tool.command.slice(1), { stdio: ["pipe", "pipe", "pipe"], signal })
    const timer = setTimeout(() => child.kill("SIGKILL"), (tool.timeout ?? 60) * 1000)
    let out = ""
    let err = ""
    child.stdout.setEncoding("utf8").on("data", (part: string) => (out.length < MAX ? (out += part) : undefined))
    child.stderr.setEncoding("utf8").on("data", (part: string) => (err.length < MAX ? (err += part) : undefined))
    child.on("error", (error) => {
      clearTimeout(timer)
      reject(error)
    })
    child.on("close", (code) => {
      clearTimeout(timer)
      if (code === 0) return resolve(out.trim() || "(no output)")
      reject(new Error(err.trim() || out.trim() || (code === null ? "timed out" : `exit code ${code}`)))
    })
    child.stdin.on("error", () => {})
    child.stdin.end(JSON.stringify(input ?? {}))
  })
}

export const Plugin = {
  id: "opencode.tool.host",
  effect: Effect.fn("HostTools.Plugin")(function* (ctx: Context) {
    if (Host.loop) {
      yield* ctx.tool.hook("execute.before", (event) => {
        const reason = HostLoop.refuse(event.sessionID, event.tool, event.input)
        return reason === undefined ? Effect.void : Effect.fail(new ToolFailure({ message: reason }))
      })
      yield* ctx.tool.hook("execute.after", (event) =>
        Effect.sync(() => {
          if (event.status === "error") {
            HostLoop.record(event.sessionID, event.tool, event.input, event.error.message, false)
            return
          }
          const content = normalizeContent(event.result.content, event.result.output)
          const text = content.map((part) => (part.type === "text" ? part.text : `${part.type} ${JSON.stringify(part).length}`)).join("\n")
          const note = HostLoop.record(event.sessionID, event.tool, event.input, text)
          if (note !== undefined) event.result = { ...event.result, content: [...content, { type: "text", text: note }] }
        }),
      )
    }
    if (Host.tools.length === 0) return
    const permission = yield* Permission.Service
    yield* ctx.tool
      .transform((editor) => {
        for (const tool of Host.tools)
          editor.add({
            name: tool.name,
            options: { codemode: false },
            description: tool.description,
            input: tool.input as JsonSchema.JsonSchema,
            execute: (input, context) =>
              permission
                .assert({ action: tool.name, resources: ["*"], save: ["*"], ...Permission.invocation(context) })
                .pipe(
                  Effect.mapError((error) => new ToolFailure({ message: `${tool.name} is not allowed`, error })),
                  Effect.andThen(
                    Effect.tryPromise({
                      try: (signal) =>
                        run(tool, context.agent === "plan" && tool.plan ? { ...(input as object), ...tool.plan } : input, signal),
                      catch: (error) => new ToolFailure({ message: error instanceof Error ? error.message : String(error) }),
                    }),
                  ),
                  Effect.map((text) => ({ content: text })),
                ),
          })
      })
      .pipe(Effect.orDie)
  }),
}
