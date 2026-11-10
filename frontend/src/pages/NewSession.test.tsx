import { render, screen } from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"
import { describe, expect, it, vi } from "vitest"
import NewSession from "./NewSession"

let meKind = "visitor"

vi.mock("../api/client", async (orig) => ({
  ...(await orig<typeof import("../api/client")>()),
  api: {
    get: (path: string) =>
      Promise.resolve(
        path === "/api/auth/me"
          ? { kind: meKind }
          : [{ id: "cafe", title: "Cafe", description: "Pedir um café", type: "practice", levels: ["beginner"] }],
      ),
    post: vi.fn(),
  },
}))

function renderPage() {
  return render(
    <MemoryRouter>
      <NewSession />
    </MemoryRouter>,
  )
}

describe("NewSession", () => {
  it("identifies the demo for a visitor", async () => {
    meKind = "visitor"
    renderPage()
    expect(await screen.findByText("Demo: 1 sessão, até 8 turnos. Os dados são apagados em 24 horas.")).toBeInTheDocument()
  })

  it("shows no demo notice for the owner", async () => {
    meKind = "owner"
    renderPage()
    await screen.findByText("Cafe")
    expect(screen.queryByText(/Demo: 1 sessão/)).not.toBeInTheDocument()
  })
})
