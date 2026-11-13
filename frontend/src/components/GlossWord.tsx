import { useEffect, useId, useRef } from "react"
import { LEVEL_LABELS, type Gloss } from "../api/types"

interface Props {
  text: string
  gloss: Gloss
  open: boolean
  onToggle: (open: boolean) => void
}

/** Touch taps fire mouseenter right before click; ignore that click so the tap does not close what it opened. */
const TAP_WINDOW_MS = 500

export default function GlossWord({ text, gloss, open, onToggle }: Props) {
  const id = useId()
  const enteredAt = useRef(0)
  const wrapper = useRef<HTMLSpanElement>(null)

  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onToggle(false)
    }
    const onPointerDown = (e: PointerEvent) => {
      if (!wrapper.current?.contains(e.target as Node)) onToggle(false)
    }
    document.addEventListener("keydown", onKey)
    document.addEventListener("pointerdown", onPointerDown)
    return () => {
      document.removeEventListener("keydown", onKey)
      document.removeEventListener("pointerdown", onPointerDown)
    }
  }, [open, onToggle])

  const extra = gloss.word
  return (
    <span
      ref={wrapper}
      className="gloss"
      onMouseEnter={() => {
        enteredAt.current = Date.now()
        onToggle(true)
      }}
      onMouseLeave={() => onToggle(false)}
    >
      <button
        type="button"
        className={`gloss-word${extra ? " gloss-word-dataset" : ""}`}
        tabIndex={-1}
        aria-describedby={open ? id : undefined}
        onClick={() => {
          if (open && Date.now() - enteredAt.current < TAP_WINDOW_MS) return
          onToggle(!open)
        }}
      >
        {text}
      </button>
      {open && (
        <span role="tooltip" id={id} className="gloss-tip">
          <strong className="gloss-form">{text}</strong>
          <span className="gloss-lemma">
            {gloss.lemma} ({gloss.pos})
          </span>
          <span className="gloss-meaning">{gloss.meaning_pt}</span>
          {extra && (
            <>
              <span className="gloss-ipa">{extra.ipa}</span>
              <span className="gloss-level">{LEVEL_LABELS[extra.level]}</span>
              <span className="gloss-def" lang="en">
                {extra.definition}
              </span>
            </>
          )}
        </span>
      )}
    </span>
  )
}
