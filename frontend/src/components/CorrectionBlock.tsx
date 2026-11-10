import type { AnalysisOut, CorrectionKind } from "../api/types"

const KIND_LABELS: Record<CorrectionKind, string> = {
  grammar: "Gramática",
  vocab: "Vocabulário",
  naturalness: "Naturalidade",
}

export default function CorrectionBlock({ analysis }: { analysis: Pick<AnalysisOut, "status" | "corrections"> }) {
  if (analysis.status === "unavailable") {
    return <p className="correction-note">Análise indisponível para esta mensagem</p>
  }
  if (analysis.corrections.length === 0) return null
  return (
    <ul className="corrections" aria-label="Correções">
      {analysis.corrections.map((c, i) => (
        <li key={i} className="fix">
          <span className="kind">{KIND_LABELS[c.kind] ?? c.kind}</span> <del>{c.original}</del>{" "}
          <strong>{c.suggestion}</strong>
          <span className="why">{c.explanation}</span>
        </li>
      ))}
    </ul>
  )
}
