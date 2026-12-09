import { useEffect, useState } from 'react'

import { fetchHealth, type Health } from '../api/client'

export type BackendStatus =
  | { readonly kind: 'checking' }
  | { readonly kind: 'online'; readonly health: Health }
  | { readonly kind: 'offline' }

/** Check the backend once on load, then every 20 s while it is offline. */
export function useBackendStatus(): BackendStatus {
  const [status, setStatus] = useState<BackendStatus>({ kind: 'checking' })

  useEffect(() => {
    const controller = new AbortController()
    let timer: ReturnType<typeof setTimeout> | null = null
    const check = async (): Promise<void> => {
      const health = await fetchHealth(controller.signal)
      if (controller.signal.aborted) return
      if (health) {
        setStatus({ kind: 'online', health })
      } else {
        setStatus({ kind: 'offline' })
        timer = setTimeout(() => void check(), 20_000)
      }
    }
    void check()
    return () => {
      controller.abort()
      if (timer !== null) clearTimeout(timer)
    }
  }, [])

  return status
}
