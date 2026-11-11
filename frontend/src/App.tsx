import { BrowserRouter, Link, Route, Routes } from "react-router-dom"
import Footer from "./components/Footer"
import TopNav from "./components/TopNav"
import Chat from "./pages/Chat"
import History from "./pages/History"
import Home from "./pages/Home"
import Login from "./pages/Login"
import NewSession from "./pages/NewSession"
import NotFound from "./pages/NotFound"
import Privacy from "./pages/Privacy"
import Report from "./pages/Report"
import Terms from "./pages/Terms"
import Writing from "./pages/Writing"

export default function App() {
  return (
    <BrowserRouter>
      <div className="shell">
        <header className="topbar">
          <Link to="/" className="brand">
            <img src="/favicon.svg" alt="" width="28" height="28" />
            Parlo
          </Link>
          <TopNav />
        </header>
        <main className="page">
          <Routes>
            <Route path="/" element={<Home />} />
            <Route path="/login" element={<Login />} />
            <Route path="/sessions/new" element={<NewSession />} />
            <Route path="/sessions/:id" element={<Chat />} />
            <Route path="/sessions/:id/writing" element={<Writing />} />
            <Route path="/sessions/:id/report" element={<Report />} />
            <Route path="/history" element={<History />} />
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
