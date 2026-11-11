import { Info } from "lucide-react"
import { useMe } from "../api/useMe"

const TEXTS = {
  conversation: "Demo: 1 sessão, até 8 turnos. Os dados são apagados em 24 horas.",
  writing: "Demo: 1 sessão de escrita com 7 itens e uma reescrita por item. Os dados são apagados em 24 horas.",
  general: "Demo: 1 sessão de conversa e 1 de escrita. Os dados são apagados em 24 horas.",
}

/** Identifies the demo (and its limits) to visitors; renders nothing for the owner. */
export default function DemoNotice({ kind }: { kind?: "conversation" | "writing" }) {
  const me = useMe()
  if (me?.kind !== "visitor") return null
  return (
    <p className="notice">
      <Info size={18} aria-hidden="true" />
      {TEXTS[kind ?? "general"]}
    </p>
  )
}
