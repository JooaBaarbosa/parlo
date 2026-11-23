import { fireEvent, render, screen } from "@testing-library/react"
import { useState } from "react"
import { afterEach, describe, expect, it, vi } from "vitest"
import type { Gloss } from "../api/types"
import GlossWord from "./GlossWord"

const full: Gloss = {
  lemma: "wander",
  pos: "verbo",
  meaning_pt: "vagar",
  word: { ipa: "/ˈwɒndər/", level: "intermediate", definition: "to walk without a goal" },
}
const bare: Gloss = { lemma: "wander", pos: "verbo", meaning_pt: "vagar", word: null }

function Harness({ gloss }: { gloss: Gloss }) {
  const [open, setOpen] = useState(false)
  return <GlossWord text="wandered" gloss={gloss} open={open} onToggle={setOpen} />
}

afterEach(() => {
  vi.useRealTimers()
})

describe("GlossWord", () => {
  it("renders the word as plain text: no button, no role, not focusable", () => {
    render(<Harness gloss={full} />)
    expect(screen.queryByRole("button")).toBeNull()
    const word = screen.getByText("wandered", { selector: ".gloss-word" })
    expect(word.tagName).toBe("SPAN")
    expect(word).not.toHaveAttribute("role")
    expect(word).not.toHaveAttribute("tabindex")
  })

  it("keeps the tooltip open for a click right after mouseenter (touch tap)", () => {
    vi.useFakeTimers()
    vi.setSystemTime(1000)
    render(<Harness gloss={full} />)
    const btn = screen.getByText("wandered", { selector: ".gloss-word" })
    fireEvent.mouseEnter(btn)
    fireEvent.click(btn)
    expect(screen.getByRole("tooltip")).toBeInTheDocument()
  })

  it("closes on a click after the tap window", () => {
    vi.useFakeTimers()
    vi.setSystemTime(1000)
    render(<Harness gloss={full} />)
    const btn = screen.getByText("wandered", { selector: ".gloss-word" })
    fireEvent.mouseEnter(btn)
    vi.setSystemTime(2000)
    fireEvent.click(btn)
    expect(screen.queryByRole("tooltip")).toBeNull()
  })

  it("closes on pointerdown outside, but not inside the word or tooltip", () => {
    render(
      <>
        <p data-testid="outside">elsewhere</p>
        <Harness gloss={full} />
      </>,
    )
    fireEvent.click(screen.getByText("wandered", { selector: ".gloss-word" }))
    fireEvent.pointerDown(screen.getByText("wandered", { selector: ".gloss-word" }))
    fireEvent.pointerDown(screen.getByRole("tooltip"))
    expect(screen.getByRole("tooltip")).toBeInTheDocument()
    fireEvent.pointerDown(screen.getByTestId("outside"))
    expect(screen.queryByRole("tooltip")).toBeNull()
  })

  it("underlines dataset words (dotted class) differently from other glossary words", () => {
    const { unmount } = render(<GlossWord text="a" gloss={full} open={false} onToggle={() => {}} />)
    expect(screen.getByText("a", { selector: ".gloss-word" })).toHaveClass("gloss-word-dataset")
    unmount()
    render(<GlossWord text="a" gloss={bare} open={false} onToggle={() => {}} />)
    expect(screen.getByText("a", { selector: ".gloss-word" })).not.toHaveClass("gloss-word-dataset")
  })

  it("opens on hover and shows the meaning", () => {
    render(<Harness gloss={full} />)
    expect(screen.queryByRole("tooltip")).toBeNull()
    fireEvent.mouseEnter(screen.getByText("wandered", { selector: ".gloss-word" }))
    const tip = screen.getByRole("tooltip")
    expect(tip).toHaveTextContent("vagar")
    expect(tip).toHaveTextContent("wander")
    expect(tip).toHaveTextContent("verbo")
    fireEvent.mouseLeave(screen.getByText("wandered", { selector: ".gloss-word" }))
    expect(screen.queryByRole("tooltip")).toBeNull()
  })

  it("toggles on click", () => {
    render(<Harness gloss={full} />)
    const btn = screen.getByText("wandered", { selector: ".gloss-word" })
    fireEvent.click(btn)
    expect(screen.getByRole("tooltip")).toBeInTheDocument()
    fireEvent.click(btn)
    expect(screen.queryByRole("tooltip")).toBeNull()
  })

  it("closes on Escape", () => {
    render(<Harness gloss={full} />)
    fireEvent.click(screen.getByText("wandered", { selector: ".gloss-word" }))
    fireEvent.keyDown(document, { key: "Escape" })
    expect(screen.queryByRole("tooltip")).toBeNull()
  })

  it("calls onToggle with the next state", () => {
    const onToggle = vi.fn()
    render(<GlossWord text="wandered" gloss={full} open={false} onToggle={onToggle} />)
    fireEvent.click(screen.getByText("wandered", { selector: ".gloss-word" }))
    expect(onToggle).toHaveBeenCalledWith(true)
  })

  it("shows IPA, level and definition only when gloss.word exists", () => {
    const { unmount } = render(<GlossWord text="wandered" gloss={full} open onToggle={() => {}} />)
    const tip = screen.getByRole("tooltip")
    expect(tip).toHaveTextContent("/ˈwɒndər/")
    expect(tip).toHaveTextContent("Intermediário")
    expect(tip).toHaveTextContent("to walk without a goal")
    unmount()
    render(<GlossWord text="wandered" gloss={bare} open onToggle={() => {}} />)
    const tip2 = screen.getByRole("tooltip")
    expect(tip2).toHaveTextContent("vagar")
    expect(tip2).not.toHaveTextContent("Intermediário")
    expect(tip2.querySelector(".gloss-ipa")).toBeNull()
  })

  it("puts the tooltip inside a padded wrapper of the hover area, so the gap does not close it", () => {
    render(<Harness gloss={full} />)
    fireEvent.mouseEnter(screen.getByText("wandered", { selector: ".gloss-word" }))
    const tip = screen.getByRole("tooltip")
    const wrap = tip.parentElement!
    expect(wrap).toHaveClass("gloss-tip-wrap")
    expect(wrap.closest(".gloss")).not.toBeNull()
    fireEvent.mouseEnter(wrap)
    expect(screen.getByRole("tooltip")).toBeInTheDocument()
  })
})
