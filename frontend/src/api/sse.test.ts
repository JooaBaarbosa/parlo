import { afterEach, describe, expect, it, vi } from "vitest"
import { ApiError } from "./client"
import { streamEvents } from "./sse"
import type { TurnEvent } from "./types"

function mockStream(chunks: string[], init: ResponseInit = { status: 200 }) {
  const encoder = new TextEncoder()
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(encoder.encode(chunk))
      controller.close()
    },
  })
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(body, init)))
}

async function collect(): Promise<TurnEvent[]> {
  const events: TurnEvent[] = []
  for await (const event of streamEvents("/api/sessions/1/turns", { text: "hi" })) events.push(event)
  return events
}

afterEach(() => vi.unstubAllGlobals())

describe("streamEvents", () => {
  it("parses events split across chunks", async () => {
    mockStream([
      'event: tutor_delta\ndata: {"te',
      'xt": "Hel"}\n\nevent: tutor_delta\nda',
      'ta: {"text": "lo"}\n\nevent: tutor_done\ndata: {"message_id": 7}\n',
      "\n",
    ])
    expect(await collect()).toEqual([
      { type: "tutor_delta", text: "Hel" },
      { type: "tutor_delta", text: "lo" },
      { type: "tutor_done", message_id: 7 },
    ])
  })

  it("ignores comments and keepalives", async () => {
    mockStream([
      ": keepalive\n\n",
      'event: analysis\ndata: {"message_id": 7, "status": "ok", "corrections": [], "word_usage": []}\n\n',
      ": ping\n\n",
      "event: session_finished\r\ndata: {}\r\n\r\n",
    ])
    const events = await collect()
    expect(events.map((e) => e.type)).toEqual(["analysis", "session_finished"])
  })

  it("throws ApiError with the coded detail on failure", async () => {
    mockStream([JSON.stringify({ detail: { code: "turn_in_progress" } })], { status: 409 })
    const error = await collect().catch((e: unknown) => e)
    expect(error).toBeInstanceOf(ApiError)
    expect(error).toMatchObject({ status: 409, code: "turn_in_progress" })
  })
})
