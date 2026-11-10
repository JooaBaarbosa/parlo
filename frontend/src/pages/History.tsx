import { useEffect, useState } from "react"
import { Link, useNavigate } from "react-router-dom"
import { api, ApiError } from "../api/client"
import { LEVEL_LABELS, type SessionSummary } from "../api/types"

const dateFormat = new Intl.DateTimeFormat("pt-BR", { dateStyle: "short", timeStyle: "short" })

export default function History() {
  const navigate = useNavigate()
  const [sessions, setSessions] = useState<SessionSummary[] | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    api
      .get<SessionSummary[]>("/api/sessions")
      .then((data) => active && setSessions(data))
      .catch((e) => {
        if (!active) return
        if (e instanceof ApiError && e.status === 401) navigate("/login", { replace: true })
        else setError("Não foi possível carregar o histórico.")
      })
    return () => {
      active = false
    }
  }, [navigate])

  return (
    <section className="history">
      <h1>Histórico</h1>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {!error && sessions === null && <p>Carregando...</p>}
      {sessions && sessions.length === 0 && <p>Nenhuma sessão ainda</p>}
      {sessions && sessions.length > 0 && (
        <ul className="session-list">
          {sessions.map((s) => {
            const finished = s.status === "finished"
            return (
              <li key={s.id}>
                <Link to={finished ? `/sessions/${s.id}/report` : `/sessions/${s.id}`}>
                  <strong>{s.scenario_title}</strong>
                  <span>{LEVEL_LABELS[s.level]}</span>
                  <span>{finished ? "Encerrada" : "Em andamento"}</span>
                  <time dateTime={s.created_at}>{dateFormat.format(new Date(s.created_at))}</time>
                </Link>
              </li>
            )
          })}
        </ul>
      )}
    </section>
  )
}
