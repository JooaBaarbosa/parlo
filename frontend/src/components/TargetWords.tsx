import { Check } from "lucide-react"
import type { TargetWord } from "../api/types"

interface Props {
  words: TargetWord[]
  usedIds: Set<number>
}

export default function TargetWords({ words, usedIds }: Props) {
  return (
    <aside className="target-words" aria-label="Palavras da sessão">
      <h2>Palavras da sessão</h2>
      <ul>
        {words.map((w) => {
          const used = usedIds.has(w.id)
          return (
            <li key={w.id} className={used ? "used" : undefined}>
              <strong>{w.word}</strong> <span className="ipa">{w.ipa}</span>
              {used && (
                <span className="used-mark">
                  <Check size={16} aria-hidden="true" />
                  <span className="sr-only">usada corretamente</span>
                </span>
              )}
              <span className="def">{w.definition}</span>
            </li>
          )
        })}
      </ul>
    </aside>
  )
}
