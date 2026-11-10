import { BrowserRouter, Link, Route, Routes } from "react-router-dom"
import Footer from "./components/Footer"
import Home from "./pages/Home"
import Login from "./pages/Login"
import NotFound from "./pages/NotFound"
import Placeholder from "./pages/Placeholder"
import Privacy from "./pages/Privacy"
import Terms from "./pages/Terms"

export default function App() {
  return (
    <BrowserRouter>
      <div className="shell">
        <header className="topbar">
          <Link to="/" className="brand">
            <img src="/favicon.svg" alt="" width="28" height="28" />
            Parlo
          </Link>
        </header>
        <main className="page">
          <Routes>
            <Route path="/" element={<Home />} />
            <Route path="/login" element={<Login />} />
            <Route path="/sessions/new" element={<Placeholder title="Nova sessão" />} />
            <Route path="/sessions/:id" element={<Placeholder title="Conversa" />} />
            <Route path="/sessions/:id/report" element={<Placeholder title="Relatório" />} />
            <Route path="/history" element={<Placeholder title="Histórico" />} />
            <Route path="/privacidade" element={<Privacy />} />
            <Route path="/termos" element={<Terms />} />
            <Route path="*" element={<NotFound />} />
          </Routes>
        </main>
        <Footer />
      </div>
    </BrowserRouter>
  )
}
