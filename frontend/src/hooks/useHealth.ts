import { useCallback, useEffect, useState } from 'react'
import { getHealth } from '../api/client'

export type HealthState =
  | { kind: 'loading' }
  | { kind: 'ok'; username: string | null }
  | { kind: 'unreachable' }

export function useHealth() {
  const [health, setHealth] = useState<HealthState>({ kind: 'loading' })
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    let cancelled = false
    getHealth().then(
      ({ username }) => !cancelled && setHealth({ kind: 'ok', username }),
      () => !cancelled && setHealth({ kind: 'unreachable' }),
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
