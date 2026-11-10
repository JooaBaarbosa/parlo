import { render, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { MemoryRouter, Route, Routes } from "react-router-dom"
import { beforeEach, describe, expect, it, vi } from "vitest"
import { ApiError } from "../api/client"
import TopNav from "./TopNav"

// Plain function instead of vi.fn: the spy wrapper leaves a rejected promise unhandled.
let meImpl: () => Promise<unknown>
const postMock = vi.fn()

vi.mock("../api/client", async (orig) => ({
  ...(await orig<typeof import("../api/client")>()),
  api: { get: () => meImpl(), post: (...a: unknown[]) => postMock(...a) },
}))

function renderNav() {
  return render(
    <MemoryRouter initialEntries={["/history"]}>
      <TopNav />
      <Routes>
        <Route path="/history" element={<p>Página histórico</p>} />
        <Route path="/" element={<p>Página inicial</p>} />
      </Routes>
    </MemoryRouter>,
  )
}

beforeEach(() => {
  postMock.mockReset()
  postMock.mockResolvedValue(undefined)
})

describe("TopNav", () => {
  it("shows history and logout for the owner", async () => {
    meImpl = async () => ({ kind: "owner" })
    renderNav()
    expect(await screen.findByRole("link", { name: "Histórico" })).toHaveAttribute("href", "/history")
    expect(screen.getByRole("button", { name: "Sair" })).toBeInTheDocument()
  })

  it("logs out and goes home", async () => {
    meImpl = async () => ({ kind: "owner" })
    renderNav()
    const user = userEvent.setup()
    meImpl = async () => {
      throw new ApiError(401)
    }
    await user.click(await screen.findByRole("button", { name: "Sair" }))
    expect(postMock).toHaveBeenCalledWith("/api/auth/logout")
    expect(await screen.findByText("Página inicial")).toBeInTheDocument()
    await waitFor(() => expect(screen.queryByRole("button", { name: "Sair" })).not.toBeInTheDocument())
  })

  it("shows nothing for a visitor or a signed-out user", async () => {
    meImpl = async () => ({ kind: "visitor" })
    const { unmount } = renderNav()
    await screen.findByText("Página histórico")
    await waitFor(() => expect(screen.queryByRole("navigation")).not.toBeInTheDocument())
    unmount()
    meImpl = async () => {
      throw new ApiError(401)
    }
    renderNav()
    await screen.findByText("Página histórico")
    expect(screen.queryByRole("link", { name: "Histórico" })).not.toBeInTheDocument()
  })
})
