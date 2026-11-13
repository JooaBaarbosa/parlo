const key = (bookId: string) => `parlo:reading:${bookId}`

export function readLastPage(bookId: string): number | null {
  try {
    const n = Number(localStorage.getItem(key(bookId)))
    return Number.isInteger(n) && n >= 1 ? n : null
  } catch {
    return null
  }
}

export function saveLastPage(bookId: string, page: number): void {
  try {
    localStorage.setItem(key(bookId), String(page))
  } catch {
    // Storage unavailable: reading still works, just without resume.
  }
}
