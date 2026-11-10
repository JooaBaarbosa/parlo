import { render, screen } from "@testing-library/react"
import { describe, expect, it } from "vitest"
import CorrectionBlock from "./CorrectionBlock"

describe("CorrectionBlock", () => {
  it("renders original, suggestion and explanation", () => {
    render(
      <CorrectionBlock
        analysis={{
          status: "ok",
          corrections: [
            { original: "I go yesterday", suggestion: "I went yesterday", kind: "grammar", explanation: "Use o passado." },
          ],
        }}
      />,
    )
    expect(screen.getByText("I go yesterday").tagName).toBe("DEL")
    expect(screen.getByText("I went yesterday")).toBeInTheDocument()
    expect(screen.getByText("Use o passado.")).toBeInTheDocument()
    expect(screen.getByText("Gramática")).toBeInTheDocument()
  })

  it("shows unavailable message", () => {
    render(<CorrectionBlock analysis={{ status: "unavailable", corrections: [] }} />)
    expect(screen.getByText("Análise indisponível para esta mensagem")).toBeInTheDocument()
  })
})
