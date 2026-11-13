import { fireEvent, render, screen } from "@testing-library/react"
import { useState } from "react"
import { describe, expect, it, vi } from "vitest"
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

describe("GlossWord", () => {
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
