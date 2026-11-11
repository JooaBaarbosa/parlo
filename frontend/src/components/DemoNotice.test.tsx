import { render, screen } from "@testing-library/react"
import { beforeEach, describe, expect, it, vi } from "vitest"
import DemoNotice from "./DemoNotice"

let meKind = "visitor"
vi.mock("../api/useMe", () => ({ useMe: () => ({ kind: meKind }) }))

beforeEach(() => {
  meKind = "visitor"
})

describe("DemoNotice", () => {
  it("says the conversation demo limits", () => {
    render(<DemoNotice kind="conversation" />)
    expect(screen.getByText("Demo: 1 sessão, até 8 turnos. Os dados são apagados em 24 horas.")).toBeInTheDocument()
  })

  it("says the writing demo limits", () => {
    render(<DemoNotice kind="writing" />)
    expect(
      screen.getByText(
        "Demo: 1 sessão de escrita com 7 itens e uma reescrita por item. Os dados são apagados em 24 horas.",
      ),
    ).toBeInTheDocument()
  })

  it("says the general limits without a kind", () => {
    render(<DemoNotice />)
    expect(
      screen.getByText("Demo: 1 sessão de conversa e 1 de escrita. Os dados são apagados em 24 horas."),
    ).toBeInTheDocument()
  })

  it("renders nothing for the owner", () => {
    meKind = "owner"
    const { container } = render(<DemoNotice />)
    expect(container).toBeEmptyDOMElement()
  })
})
