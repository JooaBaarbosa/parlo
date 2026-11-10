import { Info } from "lucide-react"
import { useMe } from "../api/useMe"

/** Identifies the demo (and its limits) to visitors; renders nothing for the owner. */
export default function DemoNotice() {
  const me = useMe()
  if (me?.kind !== "visitor") return null
  return (
    <p className="notice">
      <Info size={18} aria-hidden="true" />
      Demo: 1 sessão, até 8 turnos. Os dados são apagados em 24 horas.
    </p>
  )
}
