import { render, screen } from "@testing-library/react"
import { describe, expect, it } from "vitest"
import Privacy from "./Privacy"

describe("Privacy", () => {
  it("covers the writing exercises", () => {
    render(<Privacy />)
    expect(screen.getByText(/Guardamos as mensagens e textos de cada sessão/)).toBeInTheDocument()
    expect(screen.getByText(/O que você escreve no chat ou nos exercícios de escrita é enviado/)).toBeInTheDocument()
    expect(screen.getByText(/Não escreva dados pessoais ou sensíveis nas conversas nem nos textos\./)).toBeInTheDocument()
  })
})
