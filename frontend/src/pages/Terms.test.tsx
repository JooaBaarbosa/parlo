import { render, screen } from "@testing-library/react"
import { describe, expect, it } from "vitest"
import Terms from "./Terms"

describe("Terms", () => {
  it("covers the reading texts", () => {
    render(<Terms />)
    expect(screen.getByRole("heading", { name: "Textos de leitura" })).toBeInTheDocument()
    expect(screen.getByText(/Project Gutenberg/)).toBeInTheDocument()
    expect(screen.getByText(/glossário é gerado por IA e pode conter erros/)).toBeInTheDocument()
  })
})
