import { render, screen } from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"
import { describe, expect, it } from "vitest"
import Home from "./Home"

describe("Home", () => {
  it("shows hero and demo button", () => {
    render(
      <MemoryRouter>
        <Home />
      </MemoryRouter>,
    )
    expect(
      screen.getByRole("heading", {
        level: 1,
        name: "Pratique conversação em inglês com um tutor de IA que treina vocabulário real",
      }),
    ).toBeInTheDocument()
    expect(screen.getByText(/brasileiros que querem falar inglês no trabalho/)).toBeInTheDocument()
    expect(screen.getByRole("button", { name: "Experimentar a demo" })).toBeInTheDocument()
    expect(screen.getByRole("link", { name: "Entrar" })).toHaveAttribute("href", "/login")
  })
})
