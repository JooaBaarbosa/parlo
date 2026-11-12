import { render, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { MemoryRouter, Route, Routes } from "react-router-dom"
import { describe, expect, it, vi } from "vitest"
import { ApiError } from "../api/client"
import NewSession from "./NewSession"

let meKind = "visitor"
const postMock = vi.fn()

vi.mock("../api/client", async (orig) => ({
  ...(await orig<typeof import("../api/client")>()),
  api: {
    get: (path: string) =>
      Promise.resolve(
        path === "/api/auth/me"
          ? { kind: meKind }
          : [{ id: "cafe", title: "Cafe", description: "Pedir um café", type: "practice", levels: ["beginner"] }],
      ),
    post: (...a: unknown[]) => postMock(...a),
  },
}))

function renderPage(entry = "/sessions/new") {
  return render(
    <MemoryRouter initialEntries={[entry]}>
      <Routes>
        <Route path="/sessions/new" element={<NewSession />} />
        <Route path="/sessions/:id" element={<p>Conversa aberta</p>} />
        <Route path="/sessions/:id/writing" element={<p>Escrita aberta</p>} />
      </Routes>
    </MemoryRouter>,
  )
}

describe("NewSession", () => {
  it("identifies the demo for a visitor", async () => {
    meKind = "visitor"
    renderPage()
    expect(await screen.findByText("Demo: 1 sessão de conversa e 1 de escrita. Os dados são apagados em 24 horas.")).toBeInTheDocument()
  })

  it("shows no demo notice for the owner", async () => {
    meKind = "owner"
    renderPage()
    await screen.findByText("Cafe")
    expect(screen.queryByText(/Demo: 1 sessão/)).not.toBeInTheDocument()
  })

  it("starts a conversation session by default", async () => {
    postMock.mockReset().mockResolvedValue({ id: "s1" })
    renderPage()
    const user = userEvent.setup()
    expect(await screen.findByRole("radio", { name: "Conversa" })).toBeChecked()
    await user.click(screen.getByRole("radio", { name: /Cafe/ }))
    await user.click(screen.getByRole("button", { name: "Começar" }))
    expect(postMock).toHaveBeenCalledWith("/api/sessions", { scenario_id: "cafe", level: "beginner", kind: "conversation" })
    expect(await screen.findByText("Conversa aberta")).toBeInTheDocument()
  })

  it("starts a writing session and opens the writing page", async () => {
    postMock.mockReset().mockResolvedValue({ id: "s2" })
    renderPage()
    const user = userEvent.setup()
    await user.click(await screen.findByRole("radio", { name: "Escrita" }))
    await user.click(screen.getByRole("radio", { name: /Cafe/ }))
    await user.click(screen.getByRole("button", { name: "Começar" }))
    await waitFor(() =>
      expect(postMock).toHaveBeenCalledWith("/api/sessions", { scenario_id: "cafe", level: "beginner", kind: "writing" }),
    )
    expect(await screen.findByText("Escrita aberta")).toBeInTheDocument()
  })

  it("preselects the writing mode from ?kind=writing", async () => {
    renderPage("/sessions/new?kind=writing")
    expect(await screen.findByRole("radio", { name: "Escrita" })).toBeChecked()
    expect(screen.getByRole("radio", { name: "Conversa" })).not.toBeChecked()
  })

  it("preselects the conversation mode from ?kind=conversation", async () => {
    renderPage("/sessions/new?kind=conversation")
    expect(await screen.findByRole("radio", { name: "Conversa" })).toBeChecked()
  })

  it("falls back to Conversa for an unknown kind", async () => {
    renderPage("/sessions/new?kind=reading")
    expect(await screen.findByRole("radio", { name: "Conversa" })).toBeChecked()
    expect(screen.getByRole("radio", { name: "Escrita" })).not.toBeChecked()
  })

  it("explains that the demo session of this mode was used", async () => {
    postMock.mockReset().mockRejectedValue(new ApiError(409, "demo_session_used"))
    renderPage()
    const user = userEvent.setup()
    await user.click(await screen.findByRole("radio", { name: /Cafe/ }))
    await user.click(screen.getByRole("button", { name: "Começar" }))
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Você já usou a sessão de demonstração deste modo. Escolha o outro modo ou entre com sua conta.",
    )
  })
})
