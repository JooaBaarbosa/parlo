import { useState } from "react"
import { Link, useLocation, useNavigate } from "react-router-dom"
import { History, LogOut } from "lucide-react"
import { api } from "../api/client"
import { useMe } from "../api/useMe"

/** Owner links in the top bar; rechecks the session on every navigation (login, logout). */
export default function TopNav() {
  const location = useLocation()
  const navigate = useNavigate()
  const me = useMe(location.key)
  const [pending, setPending] = useState(false)

  if (me?.kind !== "owner") return null

  async function logout() {
    setPending(true)
    try {
      await api.post("/api/auth/logout")
    } catch {
      // Navigate anyway: the next /api/auth/me check shows the real state.
    }
    setPending(false)
    navigate("/")
  }

  return (
    <nav className="topnav" aria-label="Conta">
      <Link to="/history" className="topnav-link">
        <History size={18} aria-hidden="true" />
        Histórico
      </Link>
      <button type="button" className="topnav-link" onClick={logout} disabled={pending}>
        <LogOut size={18} aria-hidden="true" />
        Sair
      </button>
    </nav>
  )
}
