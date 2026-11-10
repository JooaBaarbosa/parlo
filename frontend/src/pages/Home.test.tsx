import { render, screen } from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"
import { describe, expect, it, vi } from "vitest"
import { ApiError } from "../api/client"
import Home from "./Home"

// Plain function instead of vi.fn: the spy wrapper leaves a rejected promise unhandled.
let meImpl: () => Promise<unknown> = async () => {
  throw new ApiError(401)
}

vi.mock("../api/client", async (orig) => ({
  ...(await orig<typeof import("../api/client")>()),
  api: { get: () => meImpl(), post: vi.fn() },
}))

function renderHome() {
  return render(
    <MemoryRouter>
      <Home />
    </MemoryRouter>,
  )
}

describe("Home", () => {
  it("shows hero and demo button", async () => {
    meImpl = async () => {
      throw new ApiError(401)
    }
    renderHome()
    expect(
      screen.getByRole("heading", {
        level: 1,
        name: "Pratique conversação em inglês com um tutor de IA que treina vocabulário real",
      }),
    ).toBeInTheDocument()
    expect(screen.getByText(/brasileiros que querem falar inglês no trabalho/)).toBeInTheDocument()
    expect(await screen.findByRole("button", { name: "Experimentar a demo" })).toBeEnabled()
    expect(screen.getByRole("link", { name: "Entrar" })).toHaveAttribute("href", "/login")
  })

  it("sends the owner to the history instead of the demo", async () => {
    meImpl = async () => ({ kind: "owner" })
    renderHome()
    expect(await screen.findByRole("link", { name: "Ir para o histórico" })).toHaveAttribute("href", "/history")
    expect(screen.queryByRole("button", { name: "Experimentar a demo" })).not.toBeInTheDocument()
    expect(screen.queryByRole("link", { name: "Entrar" })).not.toBeInTheDocument()
  })
})
