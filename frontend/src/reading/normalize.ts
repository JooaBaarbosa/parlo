/** Mirrors backend/src/parlo/reading/words.py; both run the same shared cases. */
export const WORD_PATTERN = /\p{L}+(?:['’-]\p{L}+)*/gu

export function normalize(word: string): string {
  return word.toLowerCase().replace(/’/g, "'")
}

export interface Token {
  text: string
  word: string | null
}

/** Split text into ordered pieces; joining every `text` gives back the original. */
export function tokenize(text: string): Token[] {
  const pieces: Token[] = []
  let last = 0
  for (const match of text.matchAll(WORD_PATTERN)) {
    const start = match.index
    if (start > last) pieces.push({ text: text.slice(last, start), word: null })
    pieces.push({ text: match[0], word: normalize(match[0]) })
    last = start + match[0].length
  }
  if (last < text.length) pieces.push({ text: text.slice(last), word: null })
  return pieces
}
