import { useEffect, useState } from "react"
import { useNavigate, useSearchParams } from "react-router-dom"
import { Loader2, Play } from "lucide-react"
import DemoNotice from "../components/DemoNotice"
import { api, ApiError } from "../api/client"
import { LEVEL_LABELS, type Level, type Scenario, type ScenarioType, type SessionKind, type SessionOut } from "../api/types"

const START_ERRORS: Record<string, string> = {
  demo_session_used: "Você já usou a sessão de demonstração deste modo. Escolha o outro modo ou entre com sua conta.",
  demo_budget_exhausted: "A demo atingiu o limite de uso de hoje. Tente novamente amanhã.",
}

const GROUPS: { type: ScenarioType; title: string }[] = [
  { type: "practice", title: "Prática" },
  { type: "interview", title: "Entrevista" },
]

const MODES: { kind: SessionKind; title: string }[] = [
  { kind: "conversation", title: "Conversa" },
  { kind: "writing", title: "Escrita" },
]

function kindFromQuery(value: string | null): SessionKind {
  return value === "writing" ? "writing" : "conversation"
}

export default function NewSession() {
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const [scenarios, setScenarios] = useState<Scenario[] | null>(null)
  const [scenarioId, setScenarioId] = useState<string | null>(null)
  const [level, setLevel] = useState<Level>("intermediate")
  const [kind, setKind] = useState<SessionKind>(() => kindFromQuery(searchParams.get("kind")))
  const [pending, setPending] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    api
      .get<Scenario[]>("/api/scenarios")
      .then((data) => active && setScenarios(data))
      .catch(() => active && setError("Não foi possível carregar os cenários. Tente novamente."))
    return () => {
      active = false
    }
  }, [])

  const selected = scenarios?.find((s) => s.id === scenarioId)
  const levels = (Object.keys(LEVEL_LABELS) as Level[]).filter((l) => !selected || selected.levels.includes(l))

  function pick(s: Scenario) {
    setScenarioId(s.id)
    if (!s.levels.includes(level)) setLevel(s.levels[0] ?? "intermediate")
  }

  async function start() {
    if (!selected) return
    setPending(true)
    setError(null)
    try {
      const session = await api.post<SessionOut>("/api/sessions", { scenario_id: selected.id, level, kind })
      navigate(kind === "writing" ? `/sessions/${session.id}/writing` : `/sessions/${session.id}`)
    } catch (e) {
      const code = e instanceof ApiError ? e.code : undefined
      setError((code && START_ERRORS[code]) || "Não foi possível iniciar a sessão. Tente novamente.")
      setPending(false)
    }
  }

  return (
    <section className="new-session">
      <h1>Nova sessão</h1>
      <DemoNotice />
      {scenarios === null && !error && <p>Carregando cenários...</p>}
      {scenarios && (
        <>
          <fieldset className="scenario-group">
            <legend>Modo</legend>
            {MODES.map((m) => (
              <label key={m.kind} className="scenario-option">
                <input type="radio" name="mode" checked={kind === m.kind} onChange={() => setKind(m.kind)} />
                <span>
                  <strong>{m.title}</strong>
                </span>
              </label>
            ))}
          </fieldset>
          {GROUPS.map(({ type, title }) => {
            const items = scenarios.filter((s) => s.type === type)
            if (items.length === 0) return null
            return (
              <fieldset key={type} className="scenario-group">
                <legend>{title}</legend>
                {items.map((s) => (
                  <label key={s.id} className="scenario-option">
                    <input type="radio" name="scenario" checked={scenarioId === s.id} onChange={() => pick(s)} />
                    <span>
                      <strong>{s.title}</strong>
                      <span className="def">{s.description}</span>
                    </span>
                  </label>
                ))}
              </fieldset>
            )
          })}
          <label className="level-select">
            Nível
            <select value={level} onChange={(e) => setLevel(e.target.value as Level)}>
              {levels.map((l) => (
                <option key={l} value={l}>
                  {LEVEL_LABELS[l]}
                </option>
              ))}
            </select>
          </label>
          <button type="button" className="btn" onClick={start} disabled={!selected || pending}>
            {pending ? <Loader2 size={18} aria-hidden="true" /> : <Play size={18} aria-hidden="true" />}
            Começar
          </button>
        </>
      )}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </section>
  )
}
