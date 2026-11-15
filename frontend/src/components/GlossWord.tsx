import { useEffect, useRef } from "react"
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
      {/* Plain text on purpose: a button per word makes screen readers announce "button" all
          through the text. Keyboard and screen reader users get the "Vocabulário desta página"
          list instead. */}
      <span
        className={`gloss-word${extra ? " gloss-word-dataset" : ""}`}
        onClick={() => {
          if (open && Date.now() - enteredAt.current < TAP_WINDOW_MS) return
          onToggle(!open)
        }}
      >
        {text}
      </span>
      {open && (
        // The wrapper's padding (not a margin) bridges the word and the card, so moving the
        // mouse onto the tooltip stays inside the hover area (WCAG 1.4.13).
        <span className="gloss-tip-wrap">
          <span role="tooltip" className="gloss-tip">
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
        </span>
      )}
    </span>
  )
}
