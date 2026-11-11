import { render, screen, waitFor } from "@testing-library/react"
import { MemoryRouter, Route, Routes } from "react-router-dom"
import { beforeEach, describe, expect, it, vi } from "vitest"
import { ApiError } from "../api/client"
import History from "./History"

// Plain function instead of vi.fn: the spy wrapper leaves a rejected promise unhandled.
let getImpl: () => Promise<unknown> = async () => []
const resolveWith = (v: unknown) => (getImpl = async () => v)
const rejectWith = (e: unknown) => (getImpl = async () => { throw e })

vi.mock("../api/client", async (orig) => ({
  ...(await orig<typeof import("../api/client")>()),
  api: { get: () => getImpl(), post: vi.fn() },
}))

function renderHistory() {
  return render(
    <MemoryRouter initialEntries={["/history"]}>
      <Routes>
        <Route path="/history" element={<History />} />
        <Route path="/login" element={<p>Login</p>} />
      </Routes>
    </MemoryRouter>,
  )
}

describe("History", () => {
  beforeEach(() => resolveWith([]))

  it("shows empty state", async () => {
    resolveWith([])
    renderHistory()
    expect(await screen.findByText("Nenhuma sessão ainda")).toBeInTheDocument()
  })

  it("links finished sessions to report", async () => {
    resolveWith([
      { id: "a", kind: "conversation", scenario_title: "Standup", level: "intermediate", status: "finished", created_at: "2026-11-09T12:00:00Z" },
      { id: "b", kind: "conversation", scenario_title: "Cafe", level: "beginner", status: "active", created_at: "2026-11-09T13:00:00Z" },
    ])
    renderHistory()
    const done = await screen.findByRole("link", { name: /Standup/ })
    expect(done).toHaveAttribute("href", "/sessions/a/report")
    expect(done).toHaveTextContent("Encerrada")
    expect(done).toHaveTextContent("Intermediário")
    const active = screen.getByRole("link", { name: /Cafe/ })
    expect(active).toHaveAttribute("href", "/sessions/b")
    expect(active).toHaveTextContent("Em andamento")
  })

  it("labels the mode and links writing sessions to the writing page", async () => {
    resolveWith([
      { id: "w", kind: "writing", scenario_title: "Email", level: "beginner", status: "active", created_at: "2026-11-09T13:00:00Z" },
      { id: "c", kind: "conversation", scenario_title: "Cafe", level: "beginner", status: "active", created_at: "2026-11-09T13:00:00Z" },
      { id: "d", kind: "writing", scenario_title: "Carta", level: "beginner", status: "finished", created_at: "2026-11-09T13:00:00Z" },
    ])
    renderHistory()
    const writing = await screen.findByRole("link", { name: /Email/ })
    expect(writing).toHaveAttribute("href", "/sessions/w/writing")
    expect(writing).toHaveTextContent("Escrita")
    const conversation = screen.getByRole("link", { name: /Cafe/ })
    expect(conversation).toHaveAttribute("href", "/sessions/c")
    expect(conversation).toHaveTextContent("Conversa")
    expect(screen.getByRole("link", { name: /Carta/ })).toHaveAttribute("href", "/sessions/d/report")
  })

  it("offers a new session", async () => {
    resolveWith([])
    renderHistory()
    expect(await screen.findByRole("link", { name: "Nova sessão" })).toHaveAttribute("href", "/sessions/new")
  })

  it("redirects to login on 401", async () => {
    rejectWith(new ApiError(401))
    renderHistory()
    await waitFor(() => expect(screen.getByText("Login")).toBeInTheDocument())
  })
})
