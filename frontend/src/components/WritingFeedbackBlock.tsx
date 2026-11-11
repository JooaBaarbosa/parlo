import { AlertCircle, CheckCircle2 } from "lucide-react"
import type { Attempt } from "../api/types"
import CorrectionBlock from "./CorrectionBlock"

export default function WritingFeedbackBlock({ attempt }: { attempt: Attempt }) {
  if (attempt.status === "pending") {
    return (
      <p className="correction-note" role="status">
        Corrigindo...
      </p>
    )
  }
  if (attempt.status === "failed" || !attempt.feedback) {
    return (
      <p className="error" role="alert">
        Não foi possível corrigir este texto agora.
      </p>
    )
  }
  const fb = attempt.feedback
  const ok = fb.verdict === "correct"
  return (
    <div className="writing-feedback">
      <p className={`verdict ${ok ? "verdict-ok" : "verdict-work"}`}>
        {ok ? <CheckCircle2 size={18} aria-hidden="true" /> : <AlertCircle size={18} aria-hidden="true" />}
        {ok ? "Correto" : "Precisa de ajuste"}
      </p>
      <CorrectionBlock analysis={{ status: "ok", corrections: fb.corrections }} />
      {fb.improved_version && (
        <div className="improved">
          <h3>Versão melhorada</h3>
          <p>{fb.improved_version}</p>
        </div>
      )}
      {fb.comment && <p className="comment">{fb.comment}</p>}
    </div>
  )
}
