import { readFileSync } from "node:fs"
import { dirname, resolve } from "node:path"
import { fileURLToPath } from "node:url"
import { describe, expect, it } from "vitest"
import { normalize, tokenize } from "./normalize"

const casesPath = resolve(
  dirname(fileURLToPath(import.meta.url)),
  "../../../backend/tests/data/word-normalization-cases.json",
)
const cases = JSON.parse(readFileSync(casesPath, "utf-8")) as Array<{ text: string; words: string[] }>

describe("tokenize", () => {
  it("has shared cases to run", () => {
    expect(cases.length).toBeGreaterThan(0)
  })

  it.each(cases.map((c) => [c.text, c] as const))("matches the shared case %j", (_text, c) => {
    const pieces = tokenize(c.text)
    expect(pieces.flatMap((p) => (p.word === null ? [] : [p.word]))).toEqual(c.words)
    expect(pieces.map((p) => p.text).join("")).toBe(c.text)
  })

  it("keeps the original text of each word piece", () => {
    expect(tokenize("Don’t stop.")).toEqual([
      { text: "Don’t", word: "don't" },
      { text: " ", word: null },
      { text: "stop", word: "stop" },
      { text: ".", word: null },
    ])
  })

  it("returns nothing for an empty string", () => {
    expect(tokenize("")).toEqual([])
  })
})

describe("normalize", () => {
  it("lowercases and straightens the apostrophe", () => {
    expect(normalize("Don’t")).toBe("don't")
  })
})
