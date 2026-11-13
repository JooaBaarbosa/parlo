import { afterEach, describe, expect, it, vi } from "vitest"
import { readLastPage, saveLastPage } from "./lastPage"

afterEach(() => {
  vi.restoreAllMocks()
  localStorage.clear()
})

describe("lastPage", () => {
  it("round-trips a page under parlo:reading:<bookId>", () => {
    saveLastPage("alice", 4)
    expect(localStorage.getItem("parlo:reading:alice")).toBe("4")
    expect(readLastPage("alice")).toBe(4)
  })

  it("returns null when nothing or garbage is stored", () => {
    expect(readLastPage("alice")).toBeNull()
    localStorage.setItem("parlo:reading:alice", "abc")
    expect(readLastPage("alice")).toBeNull()
  })

  it("does not throw when localStorage is unavailable", () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("blocked")
    })
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("blocked")
    })
    expect(readLastPage("alice")).toBeNull()
    expect(() => saveLastPage("alice", 2)).not.toThrow()
  })
})
