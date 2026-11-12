import { useCallback, useEffect, useState } from "react"
import { useNavigate, useParams } from "react-router-dom"
import { ArrowRight, FileText, Loader2, PenLine, RotateCcw, Send, SkipForward } from "lucide-react"
import { api, ApiError } from "../api/client"
import { LEVEL_LABELS, type Attempt, type SessionDetail, type WritingItem } from "../api/types"
import DemoNotice from "../components/DemoNotice"
import TargetWords from "../components/TargetWords"
import WritingFeedbackBlock from "../components/WritingFeedbackBlock"

const SENTENCE_MAX_LENGTH = 300
const TASK_MAX_LENGTH = 1500
const MAX_ATTEMPTS = 2

const ERRORS: Record<string, string> = {
  demo_budget_exhausted: "A demo atingiu o limite de uso de hoje. Tente novamente amanhã.",
  demo_session_limit: "A demo atingiu o limite desta sessão.",
  session_finished: "Esta sessão já foi encerrada.",
  attempt_in_progress: "Este texto ainda está sendo corrigido. Aguarde um instante.",
  text_too_long: "O texto ficou longo demais. Encurte e tente de novo.",
  retry_required: "Esta tentativa falhou. Use Tentar de novo.",
  no_more_attempts: "Este item já usou as duas tentativas.",
}
const GENERIC_ERROR = "Não foi possível enviar o texto. Tente novamente."

function countWords(text: string): number {
  return text.trim().split(/\s+/).filter(Boolean).length
}

function upsertAttempt(item: WritingItem, attempt: Attempt): WritingItem {
  const exists = item.attempts.some((a) => a.attempt === attempt.attempt)
  return {
    ...item,
    attempts: exists
      ? item.attempts.map((a) => (a.attempt === attempt.attempt ? attempt : a))
      : [...item.attempts, attempt],
  }
}

export default function Writing() {
  const { id = "" } = useParams()
  const navigate = useNavigate()
  const [session, setSession] = useState<SessionDetail | null>(null)
  const [items, setItems] = useState<WritingItem[]>([])
  const [index, setIndex] = useState(0)
  const [text, setText] = useState("")
  const [rewriting, setRewriting] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const apply = useCallback(
    (data: SessionDetail) => {
      if (data.kind !== "writing") {
        navigate(`/sessions/${id}`, { replace: true })
        return
      }
      if (data.status === "finished") {
        navigate(`/sessions/${id}/report`, { replace: true })
        return
      }
      const first = data.items.findIndex((it) => !it.attempts.some((a) => a.status === "ok"))
      setSession(data)
      setItems(data.items)
      setIndex(first === -1 ? Math.max(data.items.length - 1, 0) : first)
    },
    [id, navigate],
  )

  useEffect(() => {
    let active = true
    api
      .get<SessionDetail>(`/api/sessions/${id}`)
      .then((data) => active && apply(data))
      .catch((e) => {
        if (!active) return
        if (e instanceof ApiError && e.status === 401) navigate("/", { replace: true })
        else setError("Não foi possível carregar a sessão.")
      })
    return () => {
      active = false
    }
  }, [id, apply, navigate])

  const item = items[index]
  const attempts = item?.attempts ?? []
  const last = attempts.length > 0 ? attempts[attempts.length - 1] : undefined
  const isTask = item?.kind === "task"
  const maxLength = isTask ? TASK_MAX_LENGTH : SENTENCE_MAX_LENGTH
  const showForm = !!item && (!last || rewriting)
  const lastFailed = last?.status === "failed"
  const canRewrite = last?.status === "ok" && attempts.length < MAX_ATTEMPTS
  const hasNext = index < items.length - 1

  async function call(path: string, body?: unknown) {
    if (!item) return
    const position = item.position
    setBusy(true)
    setError(null)
    try {
      const attempt = await api.post<Attempt>(path, body)
      setItems((prev) => prev.map((it) => (it.position === position ? upsertAttempt(it, attempt) : it)))
      setRewriting(false)
      setText("")
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) {
        navigate("/", { replace: true })
        return
      }
      if (e instanceof ApiError && e.code === "session_finished") {
        navigate(`/sessions/${id}/report`)
        return
      }
      setError((e instanceof ApiError && e.code && ERRORS[e.code]) || GENERIC_ERROR)
      await resync(position, attempts.length)
    }
    setBusy(false)
  }

  // After an error the server may already hold the attempt as failed or pending: reload the items,
  // keeping the current index and the error message.
  async function resync(position: number, attemptsBefore: number) {
    try {
      const data = await api.get<SessionDetail>(`/api/sessions/${id}`)
      setItems(data.items)
      const current = data.items.find((it) => it.position === position)
      if (current && current.attempts.length > attemptsBefore) {
        setRewriting(false)
        setText("")
      }
    } catch {
      // Keep the current screen; the error message is already shown.
    }
  }

  async function submit() {
    if (!item || busy || !text.trim()) return
    await call(`/api/sessions/${id}/items/${item.position}/attempts`, { text: text.trim() })
  }

  async function retry() {
    if (!item || busy) return
    await call(`/api/sessions/${id}/items/${item.position}/attempts/retry`)
  }

  function goTo(next: number) {
    setIndex(next)
    setText("")
    setRewriting(false)
    setError(null)
  }

  function startRewrite() {
    setText(last?.text ?? "")
    setRewriting(true)
    setError(null)
  }

  async function finish() {
    setBusy(true)
    setError(null)
    try {
      await api.post(`/api/sessions/${id}/finish`)
      navigate(`/sessions/${id}/report`)
    } catch {
      setError("Não foi possível encerrar a sessão. Tente novamente.")
      setBusy(false)
    }
  }

  if (!session || !item) {
    return error ? (
      <p className="error" role="alert">
        {error}
      </p>
    ) : (
      <p>Carregando escrita...</p>
    )
  }

  const words = countWords(text)
  const task = session.writing_task

  return (
    <section className="writing">
      <header className="chat-head">
        <div>
          <h1>{session.scenario.title}</h1>
          <p className="chat-meta">
            {LEVEL_LABELS[session.level]} · <span>Item {index + 1} de {items.length}</span>
          </p>
        </div>
        <button type="button" className="btn btn-secondary" onClick={finish} disabled={busy}>
          <FileText size={18} aria-hidden="true" />
          Encerrar e ver relatório
        </button>
      </header>
      <DemoNotice kind="writing" />
      <div className="chat-layout">
        {isTask && <TargetWords words={session.target_words} usedIds={new Set()} />}
        <div className="chat-main">
          {isTask && task ? (
            <div className="writing-prompt">
              <p className="writing-instruction">{task.instruction}</p>
              <p className="chat-meta">
                Entre {task.min_words} e {task.max_words} palavras
              </p>
            </div>
          ) : (
            item.word && (
              <div className="writing-prompt">
                <h2 className="writing-word">{item.word.word}</h2>
                <p className="chat-meta">{item.word.ipa}</p>
                <p>{item.word.definition}</p>
                <p className="writing-example">{item.word.example}</p>
              </div>
            )
          )}
          {last && !rewriting && (
            <div className="writing-sent">
              <span className="who">Seu texto{attempts.length > 1 ? ` (tentativa ${last.attempt})` : ""}</span>
              <p className="bubble user">{last.text}</p>
              <WritingFeedbackBlock attempt={last} />
            </div>
          )}
          {busy && <p role="status">Corrigindo...</p>}
          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
          {showForm && (
            <form
              className="composer"
              onSubmit={(e) => {
                e.preventDefault()
                void submit()
              }}
            >
              <label htmlFor="writing-text">Seu texto em inglês</label>
              <textarea
                id="writing-text"
                value={text}
                maxLength={maxLength}
                rows={isTask ? 8 : 3}
                onChange={(e) => setText(e.target.value)}
              />
              <div className="composer-row">
                <span className="count">
                  <span>{words} {words === 1 ? "palavra" : "palavras"}</span> · <span>{text.length}/{maxLength}</span>
                </span>
                <div className="writing-actions">
                  {!last && hasNext && (
                    <button type="button" className="btn btn-secondary" onClick={() => goTo(index + 1)} disabled={busy}>
                      <SkipForward size={18} aria-hidden="true" />
                      Pular
                    </button>
                  )}
                  {rewriting && (
                    <button type="button" className="btn btn-secondary" onClick={() => setRewriting(false)} disabled={busy}>
                      Cancelar
                    </button>
                  )}
                  <button type="submit" className="btn" disabled={busy || !text.trim()}>
                    {busy ? <Loader2 size={18} aria-hidden="true" /> : <Send size={18} aria-hidden="true" />}
                    Enviar
                  </button>
                </div>
              </div>
            </form>
          )}
          {!showForm && (
            <div className="writing-actions">
              {lastFailed && (
                <button type="button" className="btn" onClick={retry} disabled={busy}>
                  <RotateCcw size={18} aria-hidden="true" />
                  Tentar de novo
                </button>
              )}
              {canRewrite && (
                <button type="button" className="btn btn-secondary" onClick={startRewrite} disabled={busy}>
                  <PenLine size={18} aria-hidden="true" />
                  Reescrever
                </button>
              )}
              {hasNext && (
                <button type="button" className="btn btn-secondary" onClick={() => goTo(index + 1)} disabled={busy}>
                  <ArrowRight size={18} aria-hidden="true" />
                  Próximo
                </button>
              )}
            </div>
          )}
        </div>
      </div>
    </section>
  )
}
