import type { ScoreboardEntry, WordStatus } from "../api/types"

const GROUPS: { status: WordStatus; title: string; detailed: boolean }[] = [
  { status: "used_correctly", title: "Usou bem", detailed: false },
  { status: "used_incorrectly", title: "Usou com erro", detailed: true },
  { status: "not_used", title: "Não usou", detailed: true },
]

export default function Scoreboard({ entries }: { entries: ScoreboardEntry[] }) {
  return (
    <div className="scoreboard">
      {GROUPS.map(({ status, title, detailed }) => {
        const items = entries.filter((e) => e.status === status)
        if (items.length === 0) return null
        return (
          <section key={status} className="score-group" aria-label={title}>
            <h3>{title}</h3>
            <ul>
              {items.map((e) => (
                <li key={e.word_id}>
                  <strong>{e.word}</strong>
                  {detailed && (
                    <>
                      <span className="ipa">{e.ipa}</span>
                      <span className="def">{e.definition}</span>
                      <span className="example">{e.example}</span>
                    </>
                  )}
                </li>
              ))}
            </ul>
          </section>
        )
      })}
    </div>
  )
}
