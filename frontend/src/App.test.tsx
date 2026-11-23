import { render, screen, within } from "@testing-library/react"
import { describe, expect, it, vi } from "vitest"
import App from "./App"

vi.mock("./api/client", async (orig) => ({
  ...(await orig<typeof import("./api/client")>()),
  api: {
    get: async () => {
      throw new (await import("./api/client")).ApiError(401)
    },
    post: vi.fn(),
  },
}))

describe("App header", () => {
  it("shows the public Leitura link to a visitor who is not logged in", async () => {
    render(<App />)
    const nav = await screen.findByRole("navigation", { name: "Principal" })
    const link = within(nav).getByRole("link", { name: "Leitura" })
    expect(link).toHaveAttribute("href", "/leitura")
    expect(screen.queryByRole("link", { name: "Histórico" })).not.toBeInTheDocument()
  })
})
