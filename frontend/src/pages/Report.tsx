import { useEffect, useState } from "react"
import { Link, useNavigate, useParams } from "react-router-dom"
import { Info, Plus } from "lucide-react"
import { api, ApiError } from "../api/client"
import type { CorrectionKind, Me, Report as ReportData } from "../api/types"
import CorrectionBlock from "../components/CorrectionBlock"
import Scoreboard from "../components/Scoreboard"

const KINDS: { kind: CorrectionKind; title: string }[] = [
  { kind: "grammar", title: "Gramática" },
  { kind: "vocab", title: "Vocabulário" },
  { kind: "naturalness", title: "Naturalidade" },
]

export default function Report() {
  const { id = "" } = useParams()
  const navigate = useNavigate()
  const [report, setReport] = useState<ReportData | null>(null)
  const [visitor, setVisitor] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    api
      .get<ReportData>(`/api/sessions/${id}/report`)
      .then((data) => active && setReport(data))
      .catch((e) => {
        if (!active) return
        if (e instanceof ApiError && e.code === "report_not_ready") {
          navigate(`/sessions/${id}`, { replace: true })
        } else if (e instanceof ApiError && e.status === 401) {
          navigate("/login", { replace: true })
        } else if (e instanceof ApiError && e.status === 404) {
          setError("Relatório não encontrado.")
        } else {
          setError("Não foi possível carregar o relatório.")
        }
      })
    api
      .get<Me>("/api/auth/me")
      .then((me) => active && setVisitor(me.kind === "visitor"))
      .catch(() => undefined)
    return () => {
      active = false
    }
  }, [id, navigate])

  if (error)
    return (
      <p className="error" role="alert">
        {error}
      </p>
    )
  if (!report) return <p>Carregando relatório...</p>

  const interview = report.feedback?.interview
  const noCorrections = KINDS.every(({ kind }) => (report.corrections_by_kind[kind] ?? []).length === 0)
  return (
    <article className="report">
      <h1>Relatório: {report.scenario}</h1>
      {visitor && (
        <p className="notice">
          <Info size={18} aria-hidden="true" /> Esta é uma demo. Os dados desta sessão são apagados em 24 horas.
        </p>
      )}
      {report.unavailable_turns > 0 && (
        <p className="notice">
          {report.unavailable_turns === 1
            ? "1 mensagem ficou sem análise."
            : `${report.unavailable_turns} mensagens ficaram sem análise.`}
        </p>
      )}
      <section>
        <h2>Palavras-alvo</h2>
        <Scoreboard entries={report.scoreboard} />
      </section>
      <section>
        <h2>Correções</h2>
        {KINDS.map(({ kind, title }) => {
          const items = report.corrections_by_kind[kind] ?? []
          if (items.length === 0) return null
          return (
            <section key={kind} aria-label={title}>
              <h3>{title}</h3>
              <CorrectionBlock analysis={{ status: "ok", corrections: items }} />
            </section>
          )
        })}
        {noCorrections && <p>Nenhuma correção nesta sessão.</p>}
      </section>
      {report.feedback ? (
        <section>
          <h2>Pontos de melhoria</h2>
          <ul>
            {report.feedback.improvements.map((text, i) => (
              <li key={i}>{text}</li>
            ))}
          </ul>
        </section>
      ) : (
        <p className="notice">O resumo de melhorias não está disponível para esta sessão.</p>
      )}
      {interview && (
        <section>
          <h2>Avaliação da entrevista</h2>
          <dl>
            <dt>Clareza</dt>
            <dd>{interview.clarity}</dd>
            <dt>Estrutura</dt>
            <dd>{interview.structure}</dd>
            <dt>Vocabulário</dt>
            <dd>{interview.vocabulary}</dd>
          </dl>
        </section>
      )}
      <Link to="/sessions/new" className="btn">
        <Plus size={18} aria-hidden="true" />
        Nova sessão
      </Link>
    </article>
  )
}
