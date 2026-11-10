import { useEffect, useState } from "react"
import { api } from "./client"
import type { Me } from "./types"

/** Who is using the app: the actor, null when not signed in, undefined while loading. Refetches when `key` changes. */
export function useMe(key?: string): Me | null | undefined {
  const [me, setMe] = useState<Me | null | undefined>(undefined)

  useEffect(() => {
    let active = true
    api
      .get<Me>("/api/auth/me")
      .then((data) => active && setMe(data))
      .catch(() => active && setMe(null))
    return () => {
      active = false
    }
  }, [key])

  return me
}
