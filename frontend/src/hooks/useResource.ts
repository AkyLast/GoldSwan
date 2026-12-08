import { useCallback, useEffect, useRef, useState } from 'react'
import { toApiError, type ApiError } from '../api/client'

interface State<T> {
  key: string
  data: T | null
  error: ApiError | null
}

/**
 * Busca algo da API. Refaz quando `key` muda (e no reload), descartando respostas atrasadas.
 * `data` guarda o último resultado enquanto o próximo carrega.
 */
export function useResource<T>(enabled: boolean, key: string, load: () => Promise<T>) {
  const [attempt, setAttempt] = useState(0)
  const fullKey = `${key}#${attempt}`
  const [state, setState] = useState<State<T>>({ key: '', data: null, error: null })

  const loadRef = useRef(load)
  useEffect(() => {
    loadRef.current = load
  })

  useEffect(() => {
    if (!enabled) return
    let cancelled = false
    loadRef.current().then(
      (data) => !cancelled && setState({ key: fullKey, data, error: null }),
      (error: unknown) =>
        !cancelled && setState({ key: fullKey, data: null, error: toApiError(error) }),
    )
    return () => {
      cancelled = true
    }
  }, [enabled, fullKey])

  const loading = enabled && state.key !== fullKey
  const reload = useCallback(() => setAttempt((n) => n + 1), [])
  return { data: state.data, error: loading ? null : state.error, loading, reload }
}
