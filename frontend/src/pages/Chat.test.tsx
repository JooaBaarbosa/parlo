import { render, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { MemoryRouter, Route, Routes } from "react-router-dom"
import { beforeEach, describe, expect, it, vi } from "vitest"
import type { SessionDetail, TurnEvent } from "../api/types"
import { ApiError } from "../api/client"
import Chat from "./Chat"

const getMock = vi.fn()
const postMock = vi.fn()
const streamMock = vi.fn()
let meKind = "owner"

vi.mock("../api/client", async (orig) => ({
  ...(await orig<typeof import("../api/client")>()),
  api: {
    get: (path: string) => (path === "/api/auth/me" ? Promise.resolve({ kind: meKind }) : getMock(path)),
    post: (...a: unknown[]) => postMock(...a),
  },
}))
vi.mock("../api/sse", () => ({ streamEvents: (...a: unknown[]) => streamMock(...a) }))

function session(over: Partial<SessionDetail> = {}): SessionDetail {
  return {
    id: "s1",
    kind: "conversation",
    scenario: { id: "c", title: "Standup", type: "practice" },
    level: "intermediate",
    status: "active",
    target_words: [{ id: 1, word: "deadline", ipa: "/x/", definition: "prazo" }],
    turn_limit: 30,
    messages: [{ id: 1, role: "tutor", content: "Hello!" }],
    analyses: [],
    items: [],
    writing_task: null,
    ...over,
  }
}

async function* events(list: TurnEvent[]) {
  for (const e of list) yield e
}

function renderChat() {
  return render(
    <MemoryRouter initialEntries={["/sessions/s1"]}>
      <Routes>
        <Route path="/sessions/:id" element={<Chat />} />
        <Route path="/sessions/:id/writing" element={<p>Escrita</p>} />
        <Route path="/sessions/:id/report" element={<p>Relatório</p>} />
        <Route path="/" element={<p>Página inicial</p>} />
      </Routes>
    </MemoryRouter>,
  )
}

async function sendHi() {
  const user = userEvent.setup()
  await user.type(await screen.findByLabelText("Sua mensagem em inglês"), "I am late")
  await user.click(screen.getByRole("button", { name: "Enviar" }))
}

beforeEach(() => {
  meKind = "owner"
  getMock.mockReset()
  postMock.mockReset()
  streamMock.mockReset()
})

describe("Chat", () => {
  it("appends streamed tutor text and shows the correction", async () => {
    getMock.mockResolvedValue(session())
    streamMock.mockReturnValue(
      events([
        { type: "tutor_delta", text: "Nice, " },
        { type: "tutor_delta", text: "go on." },
        { type: "tutor_done", message_id: 3 },
        {
          type: "analysis",
          message_id: 2,
          status: "ok",
          corrections: [{ original: "am late", suggestion: "was late", kind: "grammar", explanation: "Passado." }],
          word_usage: [{ word_id: 1, status: "used_correctly" }],
        },
      ]),
    )
    renderChat()
    await sendHi()
    expect(await screen.findByText("Nice, go on.")).toBeInTheDocument()
    expect(await screen.findByText("was late")).toBeInTheDocument()
    expect(screen.getByText("usada corretamente")).toBeInTheDocument()
    expect(screen.getByText(/Turno 1 de 30/)).toBeInTheDocument()
  })

  it("shows retry button on reply_failed", async () => {
    getMock.mockResolvedValue(session())
    streamMock.mockReturnValue(events([{ type: "error", code: "reply_failed" }]))
    renderChat()
    await sendHi()
    expect(await screen.findByText("Não consegui responder agora")).toBeInTheDocument()
    expect(screen.getByRole("button", { name: "Tentar de novo" })).toBeInTheDocument()
  })

  it("hides corrections in interview mode", async () => {
    getMock.mockResolvedValue(session({ scenario: { id: "i", title: "Entrevista", type: "interview" } }))
    streamMock.mockReturnValue(
      events([
        { type: "tutor_done", message_id: 3 },
        {
          type: "analysis",
          message_id: 2,
          status: "ok",
          corrections: [{ original: "am late", suggestion: "was late", kind: "grammar", explanation: "Passado." }],
          word_usage: [{ word_id: 1, status: "used_correctly" }],
        },
      ]),
    )
    renderChat()
    await sendHi()
    await waitFor(() => expect(screen.getByRole("button", { name: "Enviar" })).toBeDisabled())
    await waitFor(() => expect(screen.getAllByText("Tutor").length).toBe(2))
    expect(screen.queryByText("usada corretamente")).not.toBeInTheDocument()
    expect(screen.getByText("Modo entrevista: as correções aparecem no relatório final.")).toBeInTheDocument()
    expect(screen.queryByText("was late")).not.toBeInTheDocument()
  })

  it("restores text and shows no phantom message on 429 budget", async () => {
    getMock.mockResolvedValue(session())
    streamMock.mockImplementation(() => {
      throw new ApiError(429, "demo_budget_exhausted")
    })
    renderChat()
    await sendHi()
    expect(await screen.findByText(/limite de uso de hoje/)).toBeInTheDocument()
    expect(screen.queryByText("I am late", { selector: ".bubble" })).not.toBeInTheDocument()
    expect(screen.getByLabelText("Sua mensagem em inglês")).toHaveValue("I am late")
    expect(screen.queryByRole("button", { name: "Tentar de novo" })).not.toBeInTheDocument()
    expect(screen.getByText(/Turno 0 de 30/)).toBeInTheDocument()
  })

  it("resyncs from GET on turn_in_progress without duplicating", async () => {
    const saved = [
      { id: 1, role: "tutor", content: "Hello!" },
      { id: 2, role: "user", content: "I am late" },
    ]
    getMock.mockResolvedValueOnce(session()).mockResolvedValue(session({ messages: saved }))
    streamMock.mockImplementation(() => {
      throw new ApiError(409, "turn_in_progress")
    })
    renderChat()
    await sendHi()
    expect(await screen.findByRole("button", { name: "Tentar de novo" })).toBeInTheDocument()
    expect(screen.getAllByText("I am late", { selector: ".bubble" })).toHaveLength(1)
    expect(screen.getByText(/Turno 1 de 30/)).toBeInTheDocument()
  })

  it("disables send while turn in progress", async () => {
    getMock.mockResolvedValue(session())
    let release: () => void = () => {}
    const gate = new Promise<void>((r) => (release = r))
    streamMock.mockReturnValue(
      (async function* () {
        await gate
        yield { type: "tutor_done", message_id: 3 } as TurnEvent
      })(),
    )
    renderChat()
    await sendHi()
    const user = userEvent.setup()
    await user.type(screen.getByLabelText("Sua mensagem em inglês"), "more")
    expect(screen.getByRole("button", { name: "Enviar" })).toBeDisabled()
    release()
    await waitFor(() => expect(screen.getByRole("button", { name: "Enviar" })).toBeEnabled())
  })

  it("shows retry when the last message is from the user after reload", async () => {
    getMock.mockResolvedValue(
      session({
        messages: [
          { id: 1, role: "tutor", content: "Hello!" },
          { id: 2, role: "user", content: "Hi" },
        ],
      }),
    )
    renderChat()
    expect(await screen.findByRole("button", { name: "Tentar de novo" })).toBeInTheDocument()
  })

  it("redirects writing sessions to the writing page", async () => {
    getMock.mockResolvedValue(session({ kind: "writing" }))
    renderChat()
    expect(await screen.findByText("Escrita")).toBeInTheDocument()
  })

  it("identifies the demo for a visitor", async () => {
    meKind = "visitor"
    getMock.mockResolvedValue(session({ turn_limit: 8 }))
    renderChat()
    expect(await screen.findByText("Demo: 1 sessão, até 8 turnos. Os dados são apagados em 24 horas.")).toBeInTheDocument()
  })

  it("shows no demo notice for the owner", async () => {
    getMock.mockResolvedValue(session())
    renderChat()
    await screen.findByText("Hello!")
    expect(screen.queryByText(/Demo: 1 sessão/)).not.toBeInTheDocument()
  })

  it("hints how to start when the chat is empty", async () => {
    getMock.mockResolvedValue(session({ messages: [] }))
    renderChat()
    expect(await screen.findByText("Comece a conversa em inglês.")).toBeInTheDocument()
  })

  it("redirects home when loading the session returns 401", async () => {
    getMock.mockRejectedValue(new ApiError(401))
    renderChat()
    expect(await screen.findByText("Página inicial")).toBeInTheDocument()
  })

  it("redirects home when a turn returns 401", async () => {
    getMock.mockResolvedValue(session())
    streamMock.mockImplementation(() => {
      throw new ApiError(401)
    })
    renderChat()
    await sendHi()
    expect(await screen.findByText("Página inicial")).toBeInTheDocument()
  })

  it("explains the demo session limit", async () => {
    meKind = "visitor"
    getMock.mockResolvedValue(session())
    streamMock.mockImplementation(() => {
      throw new ApiError(429, "demo_session_limit")
    })
    renderChat()
    await sendHi()
    expect(await screen.findByText("A demo atingiu o limite desta sessão.")).toBeInTheDocument()
  })
})
