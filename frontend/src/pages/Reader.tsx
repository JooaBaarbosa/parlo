import { ChevronLeft, ChevronRight } from "lucide-react"
import { useEffect, useMemo, useRef, useState } from "react"
import { Link, useParams } from "react-router-dom"
import { api, ApiError } from "../api/client"
import type { ReadingPage } from "../api/types"
import GlossWord from "../components/GlossWord"
import { saveLastPage } from "../reading/lastPage"
import { tokenize } from "../reading/normalize"

type Result = { kind: "ok"; data: ReadingPage } | { kind: "missing" } | { kind: "error" }

/** A result belongs to the request it answered, so a new page shows "loading" without resetting state in the effect. */
type State = { request: string; result: Result }

export default function Reader() {
  const { bookId = "", page = "1" } = useParams()
  const request = `${bookId}/${page}`
  const [state, setState] = useState<State | null>(null)
  const [openKey, setOpenKey] = useState<string | null>(null)
  const title = useRef<HTMLHeadingElement>(null)
  /** Set by Anterior/Próxima so the new page's title takes focus and screen readers announce it. */
  const focusTitle = useRef(false)

  useEffect(() => {
    let active = true
    api
      .get<ReadingPage>(`/api/readings/${bookId}/pages/${page}`)
      .then((data) => {
        if (!active) return
        saveLastPage(bookId, data.page)
        setState({ request, result: { kind: "ok", data } })
      })
      .catch((e: unknown) => {
        if (!active) return
        // 422: the page in the URL is not a number, which is a missing page too.
        const missing = e instanceof ApiError && (e.status === 404 || e.status === 422)
        setState({ request, result: missing ? { kind: "missing" } : { kind: "error" } })
      })
    return () => {
      active = false
    }
  }, [bookId, page, request])

  const result = state?.request === request ? state.result : null
  const data = result?.kind === "ok" ? result.data : null
  // Object.hasOwn: a plain lookup finds inherited names such as "constructor".
  const glossFor = (word: string | null) =>
    data && word && Object.hasOwn(data.glossary, word) ? data.glossary[word] : undefined
  const paragraphs = useMemo(() => (data ? data.paragraphs.map(tokenize) : []), [data])
  useEffect(() => {
    if (data && focusTitle.current) {
      focusTitle.current = false
      title.current?.focus()
    }
  }, [data])

  const vocabulary = useMemo(() => {
    if (!data) return []
    const forms = new Set<string>()
    for (const tokens of paragraphs) {
      for (const t of tokens) {
        if (t.word && Object.hasOwn(data.glossary, t.word)) forms.add(t.word)
      }
    }
    return [...forms].sort((a, b) => a.localeCompare(b, "en")).map((form) => ({ form, gloss: data.glossary[form] }))
  }, [data, paragraphs])

  if (result === null) return <p>Carregando...</p>
  if (result.kind === "missing") {
    return (
      <section className="reader">
        <h1>Página não encontrada</h1>
        <Link to="/leitura">Voltar para os livros</Link>
      </section>
    )
  }
  if (!data) {
    return (
      <section className="reader">
        <p className="error" role="alert">
          Não foi possível carregar a página.
        </p>
        <Link to="/leitura">Voltar para os livros</Link>
      </section>
    )
  }

  const base = `/leitura/${data.book.id}`
  const turnPage = () => {
    focusTitle.current = true
  }
  return (
    <article className="reader">
      <header className="reader-head">
        <h1 ref={title} tabIndex={-1}>
          {data.book.title}
        </h1>
        <p className="reader-section">{data.section_title}</p>
        <p className="reader-counter">
          Página {data.page} de {data.total_pages}
        </p>
      </header>

      <div className="reader-body">
        {paragraphs.map((tokens, p) => (
          <p key={p}>
            {tokens.map((t, i) => {
              const key = `${data.book.id}:${data.page}:${p}:${i}`
              const gloss = glossFor(t.word)
              if (!gloss) return t.text
              return (
                <GlossWord
                  key={key}
                  text={t.text}
                  gloss={gloss}
                  open={openKey === key}
                  onToggle={(open) => setOpenKey((cur) => (open ? key : cur === key ? null : cur))}
                />
              )
            })}
          </p>
        ))}
      </div>

      <nav className="reader-nav" aria-label="Navegação entre páginas">
        {data.page > 1 ? (
          <Link to={`${base}/${data.page - 1}`} className="btn btn-secondary" onClick={turnPage}>
            <ChevronLeft size={18} aria-hidden="true" />
            Anterior
          </Link>
        ) : (
          <button type="button" className="btn btn-secondary" disabled>
            <ChevronLeft size={18} aria-hidden="true" />
            Anterior
          </button>
        )}
        {data.page < data.total_pages ? (
          <Link to={`${base}/${data.page + 1}`} className="btn" onClick={turnPage}>
            Próxima
            <ChevronRight size={18} aria-hidden="true" />
          </Link>
        ) : (
          <button type="button" className="btn" disabled>
            Próxima
            <ChevronRight size={18} aria-hidden="true" />
          </button>
        )}
      </nav>

      <section className="reader-vocab" aria-labelledby="reader-vocab-title">
        <h2 id="reader-vocab-title">Vocabulário desta página</h2>
        {vocabulary.length === 0 ? (
          <p className="empty-hint">Nenhuma palavra com glossário nesta página.</p>
        ) : (
          <dl>
            {vocabulary.map(({ form, gloss }) => (
              <div key={form} className="reader-vocab-entry">
                <dt lang="en">{form}</dt>
                <dd className="reader-vocab-pos">{gloss.pos}</dd>
                <dd>{gloss.meaning_pt}</dd>
              </div>
            ))}
          </dl>
        )}
      </section>

      <p className="reader-credit">
        {data.book.author}, {data.book.title}. Fonte:{" "}
        <a href={data.source_url} target="_blank" rel="noreferrer">
          Project Gutenberg
        </a>
        .
      </p>
    </article>
  )
}
