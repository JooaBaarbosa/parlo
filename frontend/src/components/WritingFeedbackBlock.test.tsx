import { render, screen } from "@testing-library/react"
import { describe, expect, it } from "vitest"
import type { Attempt } from "../api/types"
import WritingFeedbackBlock from "./WritingFeedbackBlock"

const feedback = {
  verdict: "correct" as const,
  corrections: [{ original: "am late", suggestion: "was late", kind: "grammar" as const, explanation: "Passado." }],
  word_usage: [],
  improved_version: "I was late for the meeting.",
  comment: "Bom texto.",
}

function attempt(over: Partial<Attempt>): Attempt {
  return { attempt: 1, text: "I am late", status: "ok", feedback, ...over }
}

describe("WritingFeedbackBlock", () => {
  it("shows a pending note", () => {
    render(<WritingFeedbackBlock attempt={attempt({ status: "pending", feedback: null })} />)
    expect(screen.getByText("Corrigindo...")).toBeInTheDocument()
  })

  it("shows an error for a failed attempt", () => {
    render(<WritingFeedbackBlock attempt={attempt({ status: "failed", feedback: null })} />)
    expect(screen.getByRole("alert")).toHaveTextContent("Não foi possível corrigir")
  })

  it("shows the correct verdict, corrections, improved version and comment", () => {
    render(<WritingFeedbackBlock attempt={attempt({})} />)
    expect(screen.getByText("Correto")).toBeInTheDocument()
    expect(screen.getByText("was late")).toBeInTheDocument()
    expect(screen.getByText("Versão melhorada")).toBeInTheDocument()
    expect(screen.getByText("I was late for the meeting.")).toBeInTheDocument()
    expect(screen.getByText("Bom texto.")).toBeInTheDocument()
  })

  it("shows the needs_work verdict", () => {
    render(<WritingFeedbackBlock attempt={attempt({ feedback: { ...feedback, verdict: "needs_work" } })} />)
    expect(screen.getByText("Precisa de ajuste")).toBeInTheDocument()
  })
})
