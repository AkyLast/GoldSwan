import { useCallback, useEffect, useState } from 'react'
import { getHealth, toApiError } from '../api/client'

export type HealthState =
  | { kind: 'loading' }
  | { kind: 'ok'; username: string | null }
  | { kind: 'unreachable' }
  | { kind: 'forbidden'; message: string }

export function useHealth() {
  const [health, setHealth] = useState<HealthState>({ kind: 'loading' })
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    let cancelled = false
    getHealth().then(
      ({ username }) => !cancelled && setHealth({ kind: 'ok', username }),
      (failure: unknown) => {
        if (cancelled) return
        const error = toApiError(failure)
        const forbidden = error.code === 'forbidden_host' || error.code === 'forbidden_origin'
        setHealth(forbidden ? { kind: 'forbidden', message: error.message } : { kind: 'unreachable' })
      },
    )
    return () => {
      cancelled = true
    }
  }, [attempt])

  const retry = useCallback(() => {
    setHealth({ kind: 'loading' })
    setAttempt((n) => n + 1)
  }, [])

  return { health, retry }
}
