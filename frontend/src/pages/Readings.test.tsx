import { render, screen } from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import Readings from "./Readings"

let getImpl: () => Promise<unknown> = async () => []

vi.mock("../api/client", async (orig) => ({
  ...(await orig<typeof import("../api/client")>()),
  api: { get: () => getImpl(), post: vi.fn() },
}))

const books = [
  { id: "alice", title: "Alice in Wonderland", author: "Lewis Carroll", level: "intermediate", gutenberg_id: 11, pages: 40 },
  { id: "peter", title: "Peter Rabbit", author: "Beatrix Potter", level: "beginner", gutenberg_id: 14838, pages: 1 },
  { id: "moby", title: "Moby Dick", author: "Herman Melville", level: "advanced", gutenberg_id: 2701, pages: 300 },
]

function renderReadings() {
  return render(
    <MemoryRouter initialEntries={["/leitura"]}>
      <Readings />
    </MemoryRouter>,
  )
}

beforeEach(() => {
  getImpl = async () => books
})
afterEach(() => {
  vi.restoreAllMocks()
  localStorage.clear()
})

describe("Readings", () => {
  it("groups books by level in order", async () => {
    renderReadings()
    await screen.findByText("Alice in Wonderland")
    const headings = screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent)
    expect(headings).toEqual(["Iniciante", "Intermediário", "Avançado"])
  })

  it("shows author, page count and a start link", async () => {
    renderReadings()
    const item = (await screen.findByText("Alice in Wonderland")).closest("li")!
    expect(item).toHaveTextContent("Lewis Carroll")
    expect(item).toHaveTextContent("40 páginas")
    expect(screen.getByText("1 página")).toBeInTheDocument()
    const links = screen.getAllByRole("link", { name: /Começar/ })
    expect(links.map((l) => l.getAttribute("href"))).toContain("/leitura/alice/1")
  })

  it("offers to continue from the saved page", async () => {
    localStorage.setItem("parlo:reading:alice", "3")
    renderReadings()
    const link = await screen.findByRole("link", { name: "Continuar na página 3" })
    expect(link).toHaveAttribute("href", "/leitura/alice/3")
  })

  it("still works when localStorage throws", async () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("blocked")
    })
    renderReadings()
    expect(await screen.findAllByRole("link", { name: /Começar/ })).toHaveLength(3)
  })

  it("shows an error when loading fails", async () => {
    getImpl = async () => {
      throw new Error("boom")
    }
    renderReadings()
    expect(await screen.findByRole("alert")).toHaveTextContent("Não foi possível carregar os livros.")
  })
})
