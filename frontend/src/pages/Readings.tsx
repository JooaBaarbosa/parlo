import { useEffect, useState } from "react"
import { Link } from "react-router-dom"
import { api } from "../api/client"
import { LEVEL_LABELS, type Book, type Level } from "../api/types"
import { readLastPage } from "../reading/lastPage"

const LEVELS = Object.keys(LEVEL_LABELS) as Level[]

export default function Readings() {
  const [books, setBooks] = useState<Book[] | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    api
      .get<Book[]>("/api/readings")
      .then((data) => active && setBooks(data))
      .catch(() => active && setError("Não foi possível carregar os livros."))
    return () => {
      active = false
    }
  }, [])

  return (
    <section className="readings">
      <h1>Leitura</h1>
      <p className="empty-hint">Livros em inglês com glossário em português para consultar enquanto você lê.</p>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {!error && books === null && <p>Carregando...</p>}
      {books && books.length === 0 && <p>Nenhum livro disponível ainda</p>}
      {books &&
        LEVELS.map((level) => {
          const group = books.filter((b) => b.level === level)
          if (group.length === 0) return null
          return (
            <div key={level} className="book-group">
              <h2>{LEVEL_LABELS[level]}</h2>
              <ul className="book-list">
                {group.map((book) => {
                  const saved = readLastPage(book.id)
                  const page = saved !== null && saved <= book.pages ? saved : null
                  return (
                    <li key={book.id}>
                      <div>
                        <strong>{book.title}</strong>
                        <span>{book.author}</span>
                        <span>{book.pages === 1 ? "1 página" : `${book.pages} páginas`}</span>
                      </div>
                      {page === null ? (
                        <Link to={`/leitura/${book.id}/1`} className="btn">
                          Começar
                        </Link>
                      ) : (
                        <Link to={`/leitura/${book.id}/${page}`} className="btn">
                          Continuar na página {page}
                        </Link>
                      )}
                    </li>
                  )
                })}
              </ul>
            </div>
          )
        })}
    </section>
  )
}
