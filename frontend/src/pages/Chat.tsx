import { useCallback, useEffect, useMemo, useRef, useState } from "react"
import { useNavigate, useParams } from "react-router-dom"
import { FileText, Loader2, RotateCcw, Send } from "lucide-react"
import { api, ApiError } from "../api/client"
import { streamEvents } from "../api/sse"
import { LEVEL_LABELS, type AnalysisOut, type SessionDetail } from "../api/types"
import CorrectionBlock from "../components/CorrectionBlock"
import DemoNotice from "../components/DemoNotice"
import TargetWords from "../components/TargetWords"

const MAX_LENGTH = 2000

interface ChatMessage {
  key: string
  role: string
  content: string
  analysis?: Pick<AnalysisOut, "status" | "corrections" | "word_usage">
}

const SEND_ERRORS: Record<string, string> = {
  turn_in_progress: "Já existe uma resposta pendente. Use Tentar de novo.",
  nothing_to_retry: "Não há resposta pendente para repetir.",
  demo_budget_exhausted: "A demo atingiu o limite de uso de hoje. Tente novamente amanhã.",
  demo_session_limit: "A demo atingiu o limite desta sessão.",
  session_finished: "Esta sessão já foi encerrada.",
}

export default function Chat() {
  const { id = "" } = useParams()
  const navigate = useNavigate()
  const [session, setSession] = useState<SessionDetail | null>(null)
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [draft, setDraft] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [text, setText] = useState("")
  const [error, setError] = useState<string | null>(null)
  const [failed, setFailed] = useState(false)
  const abortRef = useRef<AbortController | null>(null)

  const apply = useCallback(
    (data: SessionDetail) => {
    if (data.kind === "writing") {
      navigate(`/sessions/${id}/writing`, { replace: true })
      return
    }
    if (data.status === "finished") {
      navigate(`/sessions/${id}/report`, { replace: true })
      return
    }
    const byMessage = new Map(data.analyses.map((a) => [a.message_id, a]))
    setSession(data)
    setMessages(
      data.messages.map((m) => ({
        key: `m${m.id}`,
        role: m.role,
        content: m.content,
        analysis: byMessage.get(m.id),
      })),
    )
    },
    [id, navigate],
  )

  const load = useCallback(() => api.get<SessionDetail>(`/api/sessions/${id}`).then(apply), [id, apply])

  useEffect(() => {
    let active = true
    api
      .get<SessionDetail>(`/api/sessions/${id}`)
      .then((data) => active && apply(data))
      .catch((e) => {
        if (!active) return
        // An expired demo cookie: back to the home page to start again.
        if (e instanceof ApiError && e.status === 401) navigate("/", { replace: true })
        else setError("Não foi possível carregar a sessão.")
      })
    return () => {
      active = false
      abortRef.current?.abort()
    }
  }, [id, apply, navigate])

  const isInterview = session?.scenario.type === "interview"
  const turn = messages.filter((m) => m.role === "user").length
  const lastIsUser = messages.length > 0 && messages[messages.length - 1].role === "user"
  const canRetry = !busy && (failed || lastIsUser)

  const usedIds = useMemo(() => {
    const ids = new Set<number>()
    if (isInterview) return ids
    for (const m of messages)
      for (const u of m.analysis?.word_usage ?? []) if (u.status === "used_correctly") ids.add(u.word_id)
    return ids
  }, [messages, isInterview])

  const run = useCallback(
    async (path: string, body: unknown, optimistic?: { key: string; text: string }) => {
      const controller = new AbortController()
      abortRef.current = controller
      setBusy(true)
      setFailed(false)
      setError(null)
      let tutorText = ""
      try {
        for await (const event of streamEvents(path, body, controller.signal)) {
          if (event.type === "tutor_delta") {
            tutorText += event.text
            setDraft(tutorText)
          } else if (event.type === "tutor_done") {
            const content = tutorText
            setMessages((prev) => [...prev, { key: `m${event.message_id}`, role: "tutor", content }])
            tutorText = ""
            setDraft(null)
          } else if (event.type === "analysis") {
            // The event carries the user message id, unknown locally: attach to the latest user message.
            setMessages((prev) => {
              const idx = prev.map((m) => m.role).lastIndexOf("user")
              if (idx === -1) return prev
              return prev.map((m, i) => (i === idx ? { ...m, analysis: event } : m))
            })
          } else if (event.type === "error") {
            setDraft(null)
            setFailed(true)
          } else if (event.type === "session_finished") {
            navigate(`/sessions/${id}/report`)
            return
          }
        }
      } catch (e) {
        if (controller.signal.aborted) return
        setDraft(null)
        if (e instanceof ApiError && e.status === 401) {
          navigate("/", { replace: true })
          return
        }
        if (e instanceof ApiError) {
          // streamEvents only throws ApiError before streaming starts: the server saved nothing new.
          if (optimistic) {
            setMessages((prev) => prev.filter((m) => m.key !== optimistic.key))
            setText(optimistic.text)
          }
          if (e.code === "session_finished") {
            navigate(`/sessions/${id}/report`)
            return
          }
          if (e.code === "turn_in_progress" || e.code === "nothing_to_retry") {
            setText("")
            await load().catch(() => undefined)
          }
          setError((e.code && SEND_ERRORS[e.code]) || "Não foi possível enviar a mensagem. Tente novamente.")
        } else {
          setFailed(true)
          setError("Não foi possível enviar a mensagem. Tente novamente.")
        }
      }
      if (!controller.signal.aborted) setBusy(false)
    },
    [id, navigate, load],
  )

  async function send() {
    const content = text.trim()
    if (!content || busy || canRetry) return
    setText("")
    const key = `local${Date.now()}`
    setMessages((prev) => [...prev, { key, role: "user", content }])
    await run(`/api/sessions/${id}/turns`, { text: content }, { key, text: content })
  }

  async function retry() {
    await run(`/api/sessions/${id}/turns/retry`, undefined)
  }

  async function finish() {
    setBusy(true)
    try {
      await api.post(`/api/sessions/${id}/finish`)
      navigate(`/sessions/${id}/report`)
    } catch {
      setError("Não foi possível encerrar a sessão. Tente novamente.")
      setBusy(false)
    }
  }

  if (!session) {
    return error ? (
      <p className="error" role="alert">
        {error}
      </p>
    ) : (
      <p>Carregando conversa...</p>
    )
  }

  return (
    <section className="chat">
      <header className="chat-head">
        <div>
          <h1>{session.scenario.title}</h1>
          <p className="chat-meta">
            {LEVEL_LABELS[session.level]} · Turno {turn} de {session.turn_limit}
          </p>
        </div>
        <button type="button" className="btn btn-secondary" onClick={finish} disabled={busy}>
          <FileText size={18} aria-hidden="true" />
          Encerrar e ver relatório
        </button>
      </header>
      <DemoNotice kind="conversation" />
      {isInterview && <p className="notice">Modo entrevista: as correções aparecem no relatório final.</p>}
      <div className="chat-layout">
        <TargetWords words={session.target_words} usedIds={usedIds} />
        <div className="chat-main">
          <div className="messages" role="log" aria-live="polite" aria-label="Conversa">
            {messages.length === 0 && draft === null && <p className="empty-hint">Comece a conversa em inglês.</p>}
            {messages.map((m) => (
              <div key={m.key} className={`msg ${m.role}`}>
                <p className="bubble">
                  <span className="who">{m.role === "user" ? "Você" : "Tutor"}</span>
                  {m.content}
                </p>
                {!isInterview && m.role === "user" && m.analysis && <CorrectionBlock analysis={m.analysis} />}
              </div>
            ))}
            {draft !== null && (
              <div className="msg tutor">
                <p className="bubble">
                  <span className="who">Tutor</span>
                  {draft}
                </p>
              </div>
            )}
          </div>
          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
          {failed && !error && (
            <p className="error" role="alert">
              Não consegui responder agora
            </p>
          )}
          {canRetry && (
            <button type="button" className="btn btn-secondary" onClick={retry}>
              <RotateCcw size={18} aria-hidden="true" />
              Tentar de novo
            </button>
          )}
          <form
            className="composer"
            onSubmit={(e) => {
              e.preventDefault()
              void send()
            }}
          >
            <label htmlFor="message">Sua mensagem em inglês</label>
            <textarea
              id="message"
              value={text}
              maxLength={MAX_LENGTH}
              rows={3}
              onChange={(e) => setText(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault()
                  void send()
                }
              }}
            />
            <div className="composer-row">
              <span className="count">
                {text.length}/{MAX_LENGTH}
              </span>
              <button type="submit" className="btn" disabled={busy || canRetry || !text.trim()}>
                {busy ? <Loader2 size={18} aria-hidden="true" /> : <Send size={18} aria-hidden="true" />}
                Enviar
              </button>
            </div>
          </form>
        </div>
      </div>
    </section>
  )
}
