import { useState } from "react"
import { Link, useNavigate } from "react-router-dom"
import { History, Loader2, LogIn, MessageSquareText } from "lucide-react"
import { api, ApiError } from "../api/client"
import { useMe } from "../api/useMe"

const DEMO_ERRORS: Record<string, string> = {
  demo_rate_limited: "Você já usou a demo hoje neste endereço. Tente novamente amanhã.",
  demo_budget_exhausted: "A demo atingiu o limite de uso de hoje. Tente novamente amanhã.",
}

export default function Home() {
  const navigate = useNavigate()
  const me = useMe()
  const [pending, setPending] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function startDemo() {
    setPending(true)
    setError(null)
    try {
      await api.post("/api/demo/start")
      navigate("/sessions/new")
    } catch (e) {
      const code = e instanceof ApiError ? e.code : undefined
      setError((code && DEMO_ERRORS[code]) || "Não foi possível iniciar a demo. Tente novamente.")
      setPending(false)
    }
  }

  return (
    <section className="hero">
      <div>
        <h1>Pratique conversação em inglês com um tutor de IA que treina vocabulário real</h1>
        <p className="lead">
          Feito para brasileiros que querem falar inglês no trabalho, em entrevistas e no dia a dia.
          Você conversa, o tutor corrige e cada sessão traz seis palavras para você usar.
          Se preferir, treine por escrito: uma frase para cada palavra e um texto curto no final, com correção.
        </p>
        <div className="actions">
          {me?.kind === "owner" ? (
            // Starting the demo would replace the owner's cookie with a visitor one.
            <Link to="/history" className="btn">
              <History size={18} aria-hidden="true" />
              Ir para o histórico
            </Link>
          ) : (
            <>
              <button type="button" className="btn" onClick={startDemo} disabled={pending || me === undefined}>
                {pending ? (
                  <Loader2 size={18} aria-hidden="true" />
                ) : (
                  <MessageSquareText size={18} aria-hidden="true" />
                )}
                Experimentar a demo
              </button>
              <Link to="/login" className="btn btn-secondary">
                <LogIn size={18} aria-hidden="true" />
                Entrar
              </Link>
            </>
          )}
        </div>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
      </div>
      <aside className="example" aria-label="Exemplo ilustrativo de correção">
        <p className="caption">Exemplo ilustrativo de como uma correção aparece.</p>
        <p className="bubble tutor">
          <span className="who">Tutor</span>
          How did you handle the deadline last week?
        </p>
        <p className="bubble">
          <span className="who">Você</span>I <mark>prioritized</mark> the tasks and finish the report on friday.
        </p>
        <p className="fix">
          <del>finish the report on friday</del> <strong>finished the report on Friday</strong>
          <span className="why">A frase está no passado, então o verbo também fica no passado.</span>
        </p>
      </aside>
    </section>
  )
}
