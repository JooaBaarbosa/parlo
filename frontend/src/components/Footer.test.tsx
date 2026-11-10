import { render, screen } from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"
import { describe, expect, it } from "vitest"
import Footer from "./Footer"

describe("Footer", () => {
  it("links to privacy and terms", () => {
    render(
      <MemoryRouter>
        <Footer />
      </MemoryRouter>,
    )
    expect(screen.getByRole("link", { name: "Privacidade" })).toHaveAttribute("href", "/privacidade")
    expect(screen.getByRole("link", { name: "Termos" })).toHaveAttribute("href", "/termos")
    expect(screen.getByText(/Mohammad Kazem Harandi/)).toBeInTheDocument()
  })
})
