import { useEffect, useState } from "react"
import { Link, useNavigate, useParams } from "react-router-dom"
import { Info, Plus } from "lucide-react"
import { api, ApiError } from "../api/client"
import type { AnyReport, Correction, CorrectionKind, Me, Report as ReportData, WritingReport } from "../api/types"
import CorrectionBlock from "../components/CorrectionBlock"
import Scoreboard from "../components/Scoreboard"
import WritingFeedbackBlock from "../components/WritingFeedbackBlock"

const KINDS: { kind: CorrectionKind; title: string }[] = [
  { kind: "grammar", title: "Gramática" },
  { kind: "vocab", title: "Vocabulário" },
  { kind: "naturalness", title: "Naturalidade" },
]

export default function Report() {
  const { id = "" } = useParams()
  const navigate = useNavigate()
  const [report, setReport] = useState<AnyReport | null>(null)
  const [visitor, setVisitor] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    api
      .get<AnyReport>(`/api/sessions/${id}/report`)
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

  if (report.kind === "writing") return <WritingReportView report={report} visitor={visitor} />
  return <ConversationReportView report={report} visitor={visitor} />
}

function DemoNotice() {
  return (
    <p className="notice">
      <Info size={18} aria-hidden="true" /> Esta é uma demo. Os dados desta sessão são apagados em 24 horas.
    </p>
  )
}

function CorrectionsSection({ byKind }: { byKind: Record<string, Correction[]> }) {
  const noCorrections = KINDS.every(({ kind }) => (byKind[kind] ?? []).length === 0)
  return (
    <section>
      <h2>Correções</h2>
      {KINDS.map(({ kind, title }) => {
        const items = byKind[kind] ?? []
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
  )
}

function WritingReportView({ report, visitor }: { report: WritingReport; visitor: boolean }) {
  const missing = report.items_without_feedback
  return (
    <article className="report">
      <h1>Relatório: {report.scenario}</h1>
      {visitor && <DemoNotice />}
      {missing > 0 && (
        <p className="notice">{missing === 1 ? "1 item ficou sem correção." : `${missing} itens ficaram sem correção.`}</p>
      )}
      <section>
        <h2>Palavras-alvo</h2>
        <Scoreboard entries={report.scoreboard} />
      </section>
      <section>
        <h2>Tarefa</h2>
        <p>{report.task.instruction}</p>
        {report.task.attempts.map((attempt) => (
          <section key={attempt.attempt} aria-label={`Tentativa ${attempt.attempt}`}>
            <h3>Tentativa {attempt.attempt}</h3>
            <blockquote>{attempt.text}</blockquote>
            <WritingFeedbackBlock attempt={attempt} />
          </section>
        ))}
      </section>
      <CorrectionsSection byKind={report.corrections_by_kind} />
      <Link to="/sessions/new?kind=writing" className="btn">
        <Plus size={18} aria-hidden="true" />
        Nova sessão de escrita
      </Link>
    </article>
  )
}

function ConversationReportView({ report, visitor }: { report: ReportData; visitor: boolean }) {
  const interview = report.feedback?.interview
  return (
    <article className="report">
      <h1>Relatório: {report.scenario}</h1>
      {visitor && <DemoNotice />}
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
      <CorrectionsSection byKind={report.corrections_by_kind} />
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
