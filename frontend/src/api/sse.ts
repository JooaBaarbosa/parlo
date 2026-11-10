import { API_URL, toApiError } from "./client"
import type { TurnEvent } from "./types"

const EVENT_NAMES = new Set<string>([
  "tutor_delta",
  "tutor_done",
  "analysis",
  "error",
  "session_finished",
])

function parseBlock(block: string): TurnEvent | null {
  let name = ""
  const data: string[] = []
  for (const line of block.split("\n")) {
    if (line === "" || line.startsWith(":")) continue
    const sep = line.indexOf(":")
    const field = sep === -1 ? line : line.slice(0, sep)
    const value = sep === -1 ? "" : line.slice(sep + 1).replace(/^ /, "")
    if (field === "event") name = value
    else if (field === "data") data.push(value)
  }
  if (!EVENT_NAMES.has(name) || data.length === 0) return null
  try {
    const payload = JSON.parse(data.join("\n")) as object
    return { ...payload, type: name } as TurnEvent
  } catch {
    return null
  }
}

/** POST and read a Server-Sent Events stream, tolerating events split across chunks. */
export async function* streamEvents(
  path: string,
  body: unknown,
  signal?: AbortSignal,
): AsyncGenerator<TurnEvent> {
  const res = await fetch(`${API_URL}${path}`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
    body: body === undefined ? undefined : JSON.stringify(body),
    signal,
  })
  if (!res.ok) throw await toApiError(res)
  if (!res.body) return
  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ""
  try {
    for (;;) {
      const { done, value } = await reader.read()
      buffer += decoder.decode(value, { stream: !done }).replace(/\r\n?/g, "\n")
      let end = buffer.indexOf("\n\n")
      while (end !== -1) {
        const event = parseBlock(buffer.slice(0, end))
        buffer = buffer.slice(end + 2)
        if (event) yield event
        end = buffer.indexOf("\n\n")
      }
      if (done) break
    }
    const tail = parseBlock(buffer)
    if (tail) yield tail
  } finally {
    reader.releaseLock()
  }
}
