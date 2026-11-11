import { render, screen, waitFor, within } from "@testing-library/react"
import { MemoryRouter, Route, Routes } from "react-router-dom"
import { beforeEach, describe, expect, it, vi } from "vitest"
import { ApiError } from "../api/client"
import type { Report as ReportData } from "../api/types"
import Report from "./Report"

// Plain function instead of vi.fn: the spy wrapper leaves a rejected promise unhandled.
let reportImpl: () => Promise<unknown>
let meKind = "owner"

vi.mock("../api/client", async (orig) => ({
  ...(await orig<typeof import("../api/client")>()),
  api: {
    get: (path: string) => (path === "/api/auth/me" ? Promise.resolve({ kind: meKind }) : reportImpl()),
    post: vi.fn(),
  },
}))

function report(over: Partial<ReportData> = {}): ReportData {
  return {
    kind: "conversation",
    session_id: "s1",
    scenario: "Standup",
    scoreboard: [],
    corrections_by_kind: {
      grammar: [{ original: "I am late", suggestion: "I was late", kind: "grammar", explanation: "Passado." }],
      vocab: [],
      naturalness: [{ original: "very good", suggestion: "great", kind: "naturalness", explanation: "Mais natural." }],
    },
    feedback: { improvements: ["Use mais passado.", "Varie o vocabulário."], interview: null },
    unavailable_turns: 0,
    ...over,
  }
}

function resolveWith(r: ReportData) {
  reportImpl = async () => r
}
function rejectWith(e: unknown) {
  reportImpl = async () => {
    throw e
  }
}

function renderReport() {
  return render(
    <MemoryRouter initialEntries={["/sessions/s1/report"]}>
      <Routes>
        <Route path="/sessions/:id/report" element={<Report />} />
        <Route path="/sessions/:id" element={<p>Chat</p>} />
        <Route path="/login" element={<p>Login</p>} />
      </Routes>
    </MemoryRouter>,
  )
}

describe("Report", () => {
  beforeEach(() => {
    meKind = "owner"
    resolveWith(report())
  })

  it("groups corrections by kind with labels and hides empty kinds", async () => {
    renderReport()
    const grammar = await screen.findByRole("region", { name: "Gramática" })
    expect(within(grammar).getByText("I was late")).toBeInTheDocument()
    expect(screen.getByRole("region", { name: "Naturalidade" })).toBeInTheDocument()
    expect(screen.queryByRole("region", { name: "Vocabulário" })).not.toBeInTheDocument()
  })

  it("shows improvements and no interview section for practice", async () => {
    renderReport()
    expect(await screen.findByText("Use mais passado.")).toBeInTheDocument()
    expect(screen.queryByRole("heading", { name: "Avaliação da entrevista" })).not.toBeInTheDocument()
    expect(screen.getByRole("link", { name: "Nova sessão" })).toHaveAttribute("href", "/sessions/new")
  })

  it("shows the interview assessment when present", async () => {
    resolveWith(
      report({ feedback: { improvements: ["a", "b"], interview: { clarity: "Clara.", structure: "Boa.", vocabulary: "Rico." } } }),
    )
    renderReport()
    expect(await screen.findByRole("heading", { name: "Avaliação da entrevista" })).toBeInTheDocument()
    expect(screen.getByText("Clara.")).toBeInTheDocument()
    expect(screen.getByText("Rico.")).toBeInTheDocument()
  })

  it("shows a neutral note when feedback is unavailable", async () => {
    resolveWith(report({ feedback: null }))
    renderReport()
    expect(await screen.findByText(/resumo de melhorias não está disponível/)).toBeInTheDocument()
    expect(screen.queryByRole("heading", { name: "Pontos de melhoria" })).not.toBeInTheDocument()
  })

  it("notes turns without analysis only when there are some", async () => {
    resolveWith(report({ unavailable_turns: 2 }))
    renderReport()
    expect(await screen.findByText("2 mensagens ficaram sem análise.")).toBeInTheDocument()
  })

  it("does not note unanalysed turns when none", async () => {
    renderReport()
    await screen.findByRole("heading", { name: "Correções" })
    expect(screen.queryByText(/sem análise/)).not.toBeInTheDocument()
  })

  it("shows the 24h demo notice for visitors only", async () => {
    meKind = "visitor"
    renderReport()
    expect(await screen.findByText(/Esta é uma demo\. Os dados desta sessão são apagados em 24 horas/)).toBeInTheDocument()
  })

  it("omits the demo notice for the owner", async () => {
    renderReport()
    await screen.findByRole("heading", { name: "Correções" })
    expect(screen.queryByText(/Esta é uma demo/)).not.toBeInTheDocument()
  })

  it("redirects to the chat when the report is not ready", async () => {
    rejectWith(new ApiError(404, "report_not_ready"))
    renderReport()
    await waitFor(() => expect(screen.getByText("Chat")).toBeInTheDocument())
  })

  it("redirects to login on 401", async () => {
    rejectWith(new ApiError(401))
    renderReport()
    await waitFor(() => expect(screen.getByText("Login")).toBeInTheDocument())
  })

  it("shows not found for other 404s", async () => {
    rejectWith(new ApiError(404, "session_not_found"))
    renderReport()
    expect(await screen.findByRole("alert")).toHaveTextContent("Relatório não encontrado.")
  })
})
