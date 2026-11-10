import { render, screen, within } from "@testing-library/react"
import { describe, expect, it } from "vitest"
import type { ScoreboardEntry } from "../api/types"
import Scoreboard from "./Scoreboard"

const entries: ScoreboardEntry[] = [
  { word_id: 1, word: "deadline", ipa: "/dedlain/", definition: "prazo final", example: "We missed the deadline.", status: "used_correctly" },
  { word_id: 2, word: "borrow", ipa: "/borou/", definition: "pegar emprestado", example: "Can I borrow a pen?", status: "used_incorrectly" },
  { word_id: 3, word: "schedule", ipa: "/skedjul/", definition: "agenda", example: "Check the schedule.", status: "not_used" },
]

describe("Scoreboard", () => {
  it("groups words by status", () => {
    render(<Scoreboard entries={entries} />)
    expect(within(screen.getByRole("region", { name: "Usou bem" })).getByText("deadline")).toBeInTheDocument()
    expect(within(screen.getByRole("region", { name: "Usou com erro" })).getByText("borrow")).toBeInTheDocument()
    expect(within(screen.getByRole("region", { name: "Não usou" })).getByText("schedule")).toBeInTheDocument()
  })

  it("shows definition for missed words", () => {
    render(<Scoreboard entries={entries} />)
    const missed = screen.getByRole("region", { name: "Não usou" })
    expect(within(missed).getByText("agenda")).toBeInTheDocument()
    expect(within(missed).getByText("/skedjul/")).toBeInTheDocument()
    expect(within(missed).getByText("Check the schedule.")).toBeInTheDocument()
    expect(screen.queryByText("prazo final")).not.toBeInTheDocument()
  })
})
