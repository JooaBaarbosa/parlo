import { useState, type FormEvent } from "react"
import { useNavigate } from "react-router-dom"
import { Loader2, LogIn } from "lucide-react"
import { api, ApiError } from "../api/client"

export default function Login() {
  const navigate = useNavigate()
  const [username, setUsername] = useState("")
  const [password, setPassword] = useState("")
  const [pending, setPending] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function submit(event: FormEvent) {
    event.preventDefault()
    setPending(true)
    setError(null)
    try {
      await api.post("/api/auth/login", { username, password })
      navigate("/history")
    } catch (e) {
      setError(
        e instanceof ApiError && e.status === 401
          ? e.message
          : "Não foi possível entrar. Tente novamente.",
      )
      setPending(false)
    }
  }

  return (
    <section>
      <h1>Entrar</h1>
      <p>Acesso do dono do projeto. Para conhecer o Parlo sem conta, use a demo na página inicial.</p>
      <form className="login-form" onSubmit={submit}>
        <label>
          Usuário
          <input value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" required />
        </label>
        <label>
          Senha
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete="current-password"
            required
          />
        </label>
        <div>
          <button type="submit" className="btn" disabled={pending}>
            {pending ? <Loader2 size={18} aria-hidden="true" /> : <LogIn size={18} aria-hidden="true" />}
            Entrar
          </button>
        </div>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
      </form>
    </section>
  )
}
