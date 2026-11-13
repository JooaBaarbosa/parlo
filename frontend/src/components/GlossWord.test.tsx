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
  it("is not in the tab order and is not a disclosure", () => {
    render(<Harness gloss={full} />)
    const btn = screen.getByRole("button", { name: "wandered" })
    expect(btn).toHaveAttribute("tabindex", "-1")
    expect(btn).not.toHaveAttribute("aria-expanded")
  })

  it("keeps the tooltip open for a click right after mouseenter (touch tap)", () => {
    vi.useFakeTimers()
    vi.setSystemTime(1000)
    render(<Harness gloss={full} />)
    const btn = screen.getByRole("button", { name: "wandered" })
    fireEvent.mouseEnter(btn)
    fireEvent.click(btn)
    expect(screen.getByRole("tooltip")).toBeInTheDocument()
  })

  it("closes on a click after the tap window", () => {
    vi.useFakeTimers()
    vi.setSystemTime(1000)
    render(<Harness gloss={full} />)
    const btn = screen.getByRole("button", { name: "wandered" })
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
    fireEvent.click(screen.getByRole("button", { name: "wandered" }))
    fireEvent.pointerDown(screen.getByRole("button", { name: "wandered" }))
    fireEvent.pointerDown(screen.getByRole("tooltip"))
    expect(screen.getByRole("tooltip")).toBeInTheDocument()
    fireEvent.pointerDown(screen.getByTestId("outside"))
    expect(screen.queryByRole("tooltip")).toBeNull()
  })

  it("underlines dataset words (dotted class) differently from other glossary words", () => {
    const { unmount } = render(<GlossWord text="a" gloss={full} open={false} onToggle={() => {}} />)
    expect(screen.getByRole("button")).toHaveClass("gloss-word-dataset")
    unmount()
    render(<GlossWord text="a" gloss={bare} open={false} onToggle={() => {}} />)
    expect(screen.getByRole("button")).not.toHaveClass("gloss-word-dataset")
  })

  it("opens on hover and shows the meaning", () => {
    render(<Harness gloss={full} />)
    expect(screen.queryByRole("tooltip")).toBeNull()
    fireEvent.mouseEnter(screen.getByText("wandered"))
    const tip = screen.getByRole("tooltip")
    expect(tip).toHaveTextContent("vagar")
    expect(tip).toHaveTextContent("wander")
    expect(tip).toHaveTextContent("verbo")
    fireEvent.mouseLeave(screen.getByRole("button", { name: "wandered" }))
    expect(screen.queryByRole("tooltip")).toBeNull()
  })

  it("toggles on click", () => {
    render(<Harness gloss={full} />)
    const btn = screen.getByText("wandered")
    fireEvent.click(btn)
    expect(screen.getByRole("tooltip")).toBeInTheDocument()
    fireEvent.click(btn)
    expect(screen.queryByRole("tooltip")).toBeNull()
  })

  it("closes on Escape", () => {
    render(<Harness gloss={full} />)
    fireEvent.click(screen.getByText("wandered"))
    fireEvent.keyDown(document, { key: "Escape" })
    expect(screen.queryByRole("tooltip")).toBeNull()
  })

  it("calls onToggle with the next state", () => {
    const onToggle = vi.fn()
    render(<GlossWord text="wandered" gloss={full} open={false} onToggle={onToggle} />)
    fireEvent.click(screen.getByText("wandered"))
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
})
