import { fireEvent, render, screen } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { MemoryRouter, Route, Routes } from "react-router-dom"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { ApiError } from "../api/client"
import type { ReadingPage } from "../api/types"
import Reader from "./Reader"

let getImpl: (path: string) => Promise<unknown>
const getSpy = vi.fn((path: string) => getImpl(path))

vi.mock("../api/client", async (orig) => ({
  ...(await orig<typeof import("../api/client")>()),
  api: { get: (path: string) => getSpy(path), post: vi.fn() },
}))

const book = { id: "alice", title: "Alice in Wonderland", author: "Lewis Carroll", level: "intermediate", gutenberg_id: 11, pages: 12 }

function makePage(page: number, total = 12): ReadingPage {
  return {
    book: book as ReadingPage["book"],
    page,
    total_pages: total,
    section_title: "Down the Rabbit-Hole",
    paragraphs: ["Alice began to wander. Sailor’s hat, the rabbit and the zebra.", "Second paragraph here."],
    glossary: {
      wander: { lemma: "wander", pos: "verbo", meaning_pt: "vagar", word: null },
      "sailor's": {
        lemma: "sailor",
        pos: "substantivo",
        meaning_pt: "marinheiro",
        word: { ipa: "/ˈseɪlər/", level: "beginner", definition: "a person who works on a ship" },
      },
      rabbit: { lemma: "rabbit", pos: "substantivo", meaning_pt: "coelho", word: null },
    },
    source_url: "https://www.gutenberg.org/ebooks/11",
  }
}

function renderAt(page: number | string) {
  return render(
    <MemoryRouter initialEntries={[`/leitura/alice/${page}`]}>
      <Routes>
        <Route path="/leitura/:bookId/:page" element={<Reader />} />
      </Routes>
    </MemoryRouter>,
  )
}

beforeEach(() => {
  getImpl = async () => makePage(3)
})
afterEach(() => {
  getSpy.mockClear()
  localStorage.clear()
})

describe("Reader", () => {
  it("fetches the page and renders titles, counter and paragraphs", async () => {
    renderAt(3)
    expect(await screen.findByRole("heading", { name: "Alice in Wonderland" })).toBeInTheDocument()
    expect(getSpy).toHaveBeenCalledWith("/api/readings/alice/pages/3")
    expect(screen.getByText("Down the Rabbit-Hole")).toBeInTheDocument()
    expect(screen.getByText("Página 3 de 12")).toBeInTheDocument()
    expect(screen.getByText("Second paragraph here.")).toBeInTheDocument()
  })

  it("makes only glossary words interactive, including typographic apostrophes", async () => {
    renderAt(3)
    await screen.findByText("Página 3 de 12")
    const words = document.querySelectorAll(".gloss-word")
    expect([...words].map((b) => b.textContent)).toEqual(["wander", "Sailor’s", "rabbit"])
    expect(document.querySelector(".reader-body")!.textContent).toContain("zebra")
  })

  it("has no buttons inside the paragraphs, so screen readers read plain text", async () => {
    renderAt(3)
    await screen.findByText("Página 3 de 12")
    const body = document.querySelector(".reader-body")!
    expect(body.querySelectorAll("button, [role=button]")).toHaveLength(0)
  })

  it("keeps a single tooltip open at a time", async () => {
    renderAt(3)
    await screen.findByText("Página 3 de 12")
    fireEvent.click(screen.getByText("wander", { selector: ".gloss-word" }))
    expect(screen.getByRole("tooltip")).toHaveTextContent("vagar")
    fireEvent.click(screen.getByText("rabbit", { selector: ".gloss-word" }))
    const tips = screen.getAllByRole("tooltip")
    expect(tips).toHaveLength(1)
    expect(tips[0]).toHaveTextContent("coelho")
  })

  it("disables Anterior on page 1 and Próxima on the last page", async () => {
    getImpl = async () => makePage(1)
    const first = renderAt(1)
    await screen.findByText("Página 1 de 12")
    expect(screen.getByRole("button", { name: /Anterior/ })).toBeDisabled()
    expect(screen.getByRole("link", { name: /Próxima/ })).toHaveAttribute("href", "/leitura/alice/2")
    first.unmount()
    getImpl = async () => makePage(12)
    renderAt(12)
    await screen.findByText("Página 12 de 12")
    expect(screen.getByRole("button", { name: /Próxima/ })).toBeDisabled()
    expect(screen.getByRole("link", { name: /Anterior/ })).toHaveAttribute("href", "/leitura/alice/11")
  })

  it("lists page vocabulary alphabetically", async () => {
    renderAt(3)
    const section = (await screen.findByRole("heading", { name: "Vocabulário desta página" })).closest("section")!
    const items = [...section.querySelectorAll(".reader-vocab-entry")].map((e) => e.textContent ?? "")
    expect(items).toHaveLength(3)
    expect(items[0]).toContain("rabbit")
    expect(items[0]).toContain("coelho")
    expect(items[1]).toContain("sailor's")
    expect(items[2]).toContain("wander")
  })

  it("separates form, class and meaning in the vocabulary for screen readers", async () => {
    renderAt(3)
    const section = (await screen.findByRole("heading", { name: "Vocabulário desta página" })).closest("section")!
    const terms = section.querySelectorAll("dl dt")
    const defs = section.querySelectorAll("dl dd")
    expect([...terms].map((t) => t.textContent)).toEqual(["rabbit", "sailor's", "wander"])
    expect(defs[0]).toHaveTextContent("substantivo")
    expect(defs[1]).toHaveTextContent("coelho")
  })

  it("keeps glossary words out of the tab order: first Tab reaches a link or control", async () => {
    getImpl = async () => makePage(1)
    renderAt(1)
    await screen.findByText("Página 1 de 12")
    await userEvent.tab()
    const focused = document.activeElement as HTMLElement
    expect(focused.classList.contains("gloss-word")).toBe(false)
    expect(focused).toHaveAccessibleName(/Próxima/)
  })

  it("shows the credit with the source link", async () => {
    renderAt(3)
    await screen.findByText("Página 3 de 12")
    const link = screen.getByRole("link", { name: /Project Gutenberg/ })
    expect(link).toHaveAttribute("href", "https://www.gutenberg.org/ebooks/11")
    expect(document.querySelector(".reader-credit")).toHaveTextContent("Lewis Carroll")
  })

  it("saves the last page read", async () => {
    renderAt(3)
    await screen.findByText("Página 3 de 12")
    expect(localStorage.getItem("parlo:reading:alice")).toBe("3")
  })

  it("shows not found with a link back on 404", async () => {
    getImpl = async () => {
      throw new ApiError(404)
    }
    renderAt(99)
    expect(await screen.findByText("Página não encontrada")).toBeInTheDocument()
    expect(screen.getByRole("link", { name: /Voltar/ })).toHaveAttribute("href", "/leitura")
    expect(localStorage.getItem("parlo:reading:alice")).toBeNull()
  })

  it("shows not found on 422 (page number that is not a number)", async () => {
    getImpl = async () => {
      throw new ApiError(422)
    }
    renderAt("abc")
    expect(await screen.findByText("Página não encontrada")).toBeInTheDocument()
    expect(screen.queryByRole("alert")).toBeNull()
  })

  it("does not treat Object.prototype names like constructor as glossary words", async () => {
    getImpl = async () => ({ ...makePage(3), paragraphs: ["The constructor of the toString wander."] })
    renderAt(3)
    await screen.findByText("Página 3 de 12")
    const words = [...document.querySelectorAll(".gloss-word")].map((w) => w.textContent)
    expect(words).toEqual(["wander"])
    fireEvent.click(screen.getByText(/constructor/))
    expect(screen.queryByRole("tooltip")).toBeNull()
    expect(document.body).not.toHaveTextContent("undefined")
  })

  it("moves focus to the page title after Próxima and Anterior, not on first load", async () => {
    getImpl = async (path) => makePage(Number(path.split("/").pop()))
    renderAt(3)
    await screen.findByText("Página 3 de 12")
    const title = screen.getByRole("heading", { level: 1, name: "Alice in Wonderland" })
    expect(title).toHaveAttribute("tabindex", "-1")
    expect(document.activeElement).not.toBe(title)

    await userEvent.click(screen.getByRole("link", { name: /Próxima/ }))
    await screen.findByText("Página 4 de 12")
    expect(document.activeElement).toBe(screen.getByRole("heading", { level: 1 }))

    ;(document.activeElement as HTMLElement).blur()
    await userEvent.click(screen.getByRole("link", { name: /Anterior/ }))
    await screen.findByText("Página 3 de 12")
    expect(document.activeElement).toBe(screen.getByRole("heading", { level: 1 }))
  })

  it("shows a generic error on other failures", async () => {
    getImpl = async () => {
      throw new ApiError(500)
    }
    renderAt(3)
    expect(await screen.findByRole("alert")).toHaveTextContent("Não foi possível carregar")
  })
})
