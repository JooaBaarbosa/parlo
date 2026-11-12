import { render, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { MemoryRouter, Route, Routes } from "react-router-dom"
import { beforeEach, describe, expect, it, vi } from "vitest"
import type { Attempt, SessionDetail, WritingItem } from "../api/types"
import { ApiError } from "../api/client"
import Writing from "./Writing"

const getMock = vi.fn()
const postMock = vi.fn()
let meKind = "owner"

vi.mock("../api/client", async (orig) => ({
  ...(await orig<typeof import("../api/client")>()),
  api: {
    get: (path: string) => (path === "/api/auth/me" ? Promise.resolve({ kind: meKind }) : getMock(path)),
    post: (...a: unknown[]) => postMock(...a),
  },
}))

const feedback = {
  verdict: "needs_work" as const,
  corrections: [{ original: "am late", suggestion: "was late", kind: "grammar" as const, explanation: "Passado." }],
  word_usage: [],
  improved_version: "I was late for the standup.",
  comment: "Quase la.",
}

function attempt(n: number, over: Partial<Attempt> = {}): Attempt {
  return { attempt: n, text: "I am late", status: "ok", feedback, ...over }
}

function sentence(position: number, attempts: Attempt[] = []): WritingItem {
  return {
    position,
    kind: "sentence",
    word: { id: position, word: `word${position}`, ipa: "/x/", definition: "def", example: "An example." },
    attempts,
  }
}

function session(over: Partial<SessionDetail> = {}): SessionDetail {
  return {
    id: "s1",
    kind: "writing",
    scenario: { id: "w", title: "Escrita", type: "practice" },
    level: "intermediate",
    status: "active",
    target_words: [],
    turn_limit: 0,
    messages: [],
    analyses: [],
    items: [sentence(1), sentence(2)],
    writing_task: null,
    ...over,
  }
}

function renderWriting() {
  return render(
    <MemoryRouter initialEntries={["/sessions/s1/writing"]}>
      <Routes>
        <Route path="/sessions/:id/writing" element={<Writing />} />
        <Route path="/sessions/:id" element={<p>Chat</p>} />
        <Route path="/sessions/:id/report" element={<p>Relatório</p>} />
        <Route path="/" element={<p>Página inicial</p>} />
      </Routes>
    </MemoryRouter>,
  )
}

async function type(text: string) {
  const user = userEvent.setup()
  const box = await screen.findByLabelText("Seu texto em inglês")
  await user.clear(box)
  await user.type(box, text)
  return user
}

beforeEach(() => {
  meKind = "owner"
  getMock.mockReset()
  postMock.mockReset()
})

describe("Writing", () => {
  it("redirects conversation sessions to the chat", async () => {
    getMock.mockResolvedValue(session({ kind: "conversation" }))
    renderWriting()
    expect(await screen.findByText("Chat")).toBeInTheDocument()
  })

  it("redirects finished sessions to the report", async () => {
    getMock.mockResolvedValue(session({ status: "finished" }))
    renderWriting()
    expect(await screen.findByText("Relatório")).toBeInTheDocument()
  })

  it("sends the sentence and shows the correction", async () => {
    getMock.mockResolvedValue(session())
    postMock.mockResolvedValue(attempt(1))
    renderWriting()
    expect(await screen.findByText("Item 1 de 2")).toBeInTheDocument()
    expect(screen.getByText("word1")).toBeInTheDocument()
    expect(screen.getByText("An example.")).toBeInTheDocument()
    const user = await type("I am late")
    await user.click(screen.getByRole("button", { name: "Enviar" }))
    expect(await screen.findByText("was late")).toBeInTheDocument()
    expect(postMock).toHaveBeenCalledWith("/api/sessions/s1/items/1/attempts", { text: "I am late" })
    expect(screen.getByRole("button", { name: "Reescrever" })).toBeInTheDocument()
    expect(screen.getByRole("button", { name: "Próximo" })).toBeInTheDocument()
  })

  it("rewrites once: attempt 2 is sent and Reescrever goes away", async () => {
    getMock.mockResolvedValue(session())
    postMock.mockResolvedValueOnce(attempt(1)).mockResolvedValueOnce(attempt(2, { text: "I was late" }))
    renderWriting()
    const user = await type("I am late")
    await user.click(screen.getByRole("button", { name: "Enviar" }))
    await user.click(await screen.findByRole("button", { name: "Reescrever" }))
    const box = screen.getByLabelText("Seu texto em inglês")
    expect(box).toHaveValue("I am late")
    await user.clear(box)
    await user.type(box, "I was late")
    await user.click(screen.getByRole("button", { name: "Enviar" }))
    await waitFor(() =>
      expect(postMock).toHaveBeenLastCalledWith("/api/sessions/s1/items/1/attempts", { text: "I was late" }),
    )
    expect(await screen.findByText("I was late", { selector: ".bubble" })).toBeInTheDocument()
    expect(screen.queryByRole("button", { name: "Reescrever" })).not.toBeInTheDocument()
    expect(screen.getByRole("button", { name: "Próximo" })).toBeInTheDocument()
  })

  it("skips without calling the API", async () => {
    getMock.mockResolvedValue(session())
    renderWriting()
    const user = userEvent.setup()
    await user.click(await screen.findByRole("button", { name: "Pular" }))
    expect(await screen.findByText("Item 2 de 2")).toBeInTheDocument()
    expect(postMock).not.toHaveBeenCalled()
  })

  it("shows the task instruction and a word counter", async () => {
    getMock.mockResolvedValue(
      session({
        target_words: [1, 2, 3, 4, 5, 6].map((n) => ({ id: n, word: `tw${n}`, ipa: "/x/", definition: "d" })),
        items: [{ position: 1, kind: "task", word: null, attempts: [] }],
        writing_task: { genre: "email", instruction: "Escreva um email curto.", min_words: 10, max_words: 20 },
      }),
    )
    renderWriting()
    expect(await screen.findByText("Escreva um email curto.")).toBeInTheDocument()
    expect(screen.getByText("Entre 10 e 20 palavras")).toBeInTheDocument()
    expect(screen.getByText("tw6")).toBeInTheDocument()
    await type("one two three four five six seven eight nine ten eleven twelve")
    expect(screen.getByText("12 palavras")).toBeInTheDocument()
  })

  it("retries a failed attempt through /retry", async () => {
    getMock.mockResolvedValue(session({ items: [sentence(1, [attempt(1, { status: "failed", feedback: null })])] }))
    postMock.mockResolvedValue(attempt(1))
    renderWriting()
    const user = userEvent.setup()
    await user.click(await screen.findByRole("button", { name: "Tentar de novo" }))
    expect(postMock).toHaveBeenCalledWith("/api/sessions/s1/items/1/attempts/retry", undefined)
    expect(await screen.findByText("was late")).toBeInTheDocument()
    expect(screen.queryByRole("button", { name: "Tentar de novo" })).not.toBeInTheDocument()
  })

  it("explains an exhausted demo budget", async () => {
    getMock.mockResolvedValue(session())
    postMock.mockRejectedValue(new ApiError(429, "demo_budget_exhausted"))
    renderWriting()
    const user = await type("I am late")
    await user.click(screen.getByRole("button", { name: "Enviar" }))
    expect(await screen.findByText(/limite de uso de hoje/)).toBeInTheDocument()
    expect(screen.getByLabelText("Seu texto em inglês")).toHaveValue("I am late")
  })

  it("resyncs after a 429 and offers Tentar de novo for the failed attempt", async () => {
    getMock
      .mockResolvedValueOnce(session())
      .mockResolvedValueOnce(session({ items: [sentence(1, [attempt(1, { status: "failed", feedback: null })]), sentence(2)] }))
    postMock.mockRejectedValue(new ApiError(429, "demo_session_limit"))
    renderWriting()
    const user = await type("I am late")
    await user.click(screen.getByRole("button", { name: "Enviar" }))
    expect(await screen.findByRole("button", { name: "Tentar de novo" })).toBeInTheDocument()
    expect(getMock).toHaveBeenCalledTimes(2)
    expect(getMock).toHaveBeenLastCalledWith("/api/sessions/s1")
    expect(screen.getByText("Item 1 de 2")).toBeInTheDocument()
    expect(screen.getByText(/limite desta sessão/)).toBeInTheDocument()
  })

  it("resyncs after a network error", async () => {
    getMock
      .mockResolvedValueOnce(session())
      .mockResolvedValueOnce(session({ items: [sentence(1, [attempt(1, { status: "failed", feedback: null })]), sentence(2)] }))
    postMock.mockRejectedValue(new TypeError("Failed to fetch"))
    renderWriting()
    const user = await type("I am late")
    await user.click(screen.getByRole("button", { name: "Enviar" }))
    expect(await screen.findByRole("button", { name: "Tentar de novo" })).toBeInTheDocument()
    expect(screen.getByText(/Não foi possível enviar o texto/)).toBeInTheDocument()
  })

  it("explains retry_required", async () => {
    getMock.mockResolvedValue(session())
    postMock.mockRejectedValue(new ApiError(409, "retry_required"))
    renderWriting()
    const user = await type("I am late")
    await user.click(screen.getByRole("button", { name: "Enviar" }))
    expect(await screen.findByRole("alert")).toHaveTextContent("Esta tentativa falhou. Use Tentar de novo.")
  })

  it("explains no_more_attempts", async () => {
    getMock.mockResolvedValue(session())
    postMock.mockRejectedValue(new ApiError(409, "no_more_attempts"))
    renderWriting()
    const user = await type("I am late")
    await user.click(screen.getByRole("button", { name: "Enviar" }))
    expect(await screen.findByRole("alert")).toHaveTextContent("Este item já usou as duas tentativas.")
  })

  it("shows a status while the text is being corrected", async () => {
    getMock.mockResolvedValue(session())
    let resolve: (a: Attempt) => void = () => {}
    postMock.mockReturnValue(new Promise<Attempt>((r) => (resolve = r)))
    renderWriting()
    const user = await type("I am late")
    await user.click(screen.getByRole("button", { name: "Enviar" }))
    expect(await screen.findByRole("status")).toHaveTextContent("Corrigindo...")
    resolve(attempt(1))
    expect(await screen.findByText("was late")).toBeInTheDocument()
    expect(screen.queryByRole("status")).not.toBeInTheDocument()
  })

  it("shows a generic message when the error has no code", async () => {
    getMock.mockResolvedValue(session())
    postMock.mockRejectedValue(new ApiError(422))
    renderWriting()
    const user = await type("I am late")
    await user.click(screen.getByRole("button", { name: "Enviar" }))
    expect(await screen.findByRole("alert")).toHaveTextContent("Não foi possível enviar o texto")
  })

  it("finishes the session and opens the report", async () => {
    getMock.mockResolvedValue(session())
    postMock.mockResolvedValue({})
    renderWriting()
    const user = userEvent.setup()
    await user.click(await screen.findByRole("button", { name: "Encerrar e ver relatório" }))
    expect(postMock).toHaveBeenCalledWith("/api/sessions/s1/finish")
    expect(await screen.findByText("Relatório")).toBeInTheDocument()
  })

  it("identifies the writing demo for a visitor", async () => {
    meKind = "visitor"
    getMock.mockResolvedValue(session())
    renderWriting()
    expect(
      await screen.findByText(
        "Demo: 1 sessão de escrita com 7 itens e uma reescrita por item. Os dados são apagados em 24 horas.",
      ),
    ).toBeInTheDocument()
    expect(screen.queryByText(/turnos/)).not.toBeInTheDocument()
  })

  it("redirects home when loading returns 401", async () => {
    getMock.mockRejectedValue(new ApiError(401))
    renderWriting()
    expect(await screen.findByText("Página inicial")).toBeInTheDocument()
  })
})
