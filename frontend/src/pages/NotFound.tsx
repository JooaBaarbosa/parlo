import { Link } from "react-router-dom"

export default function NotFound() {
  return (
    <section>
      <h1>Página não encontrada</h1>
      <p>O endereço não existe ou foi movido.</p>
      <Link to="/" className="btn">
        Voltar ao início
      </Link>
    </section>
  )
}
