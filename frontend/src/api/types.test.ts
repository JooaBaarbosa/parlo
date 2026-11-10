import { describe, expect, it } from "vitest"
import { LEVEL_LABELS } from "./types"

describe("LEVEL_LABELS", () => {
  it("labels the backend level literals in pt-BR", () => {
    expect(LEVEL_LABELS).toEqual({
      beginner: "Iniciante",
      intermediate: "Intermediário",
      advanced: "Avançado",
    })
  })
})
