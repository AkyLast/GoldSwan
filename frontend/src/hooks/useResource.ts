import { useCallback, useEffect, useRef, useState } from 'react'
import { toApiError, type ApiError } from '../api/client'

interface State<T> {
  key: string
  /** A chave sem a tentativa: dados só sobrevivem a uma falha da mesma consulta. */
  baseKey: string
  data: T | null
  error: ApiError | null
}

interface Options {
  /**
   * Falha numa recarga (mesma `key`) não apaga o que já está na tela: `error` fica nulo e o motivo vai para
   * `refreshError`. Falha de uma consulta nova (outra `key`) continua sendo `error`, sem dados.
   */
  keepOnReloadError?: boolean
}

/**
 * Busca algo da API. Refaz quando `key` muda (e no reload), descartando respostas atrasadas.
 * `data` guarda o último resultado enquanto o próximo carrega.
 */
export function useResource<T>(enabled: boolean, key: string, load: () => Promise<T>, options: Options = {}) {
  const [attempt, setAttempt] = useState(0)
  const fullKey = `${key}#${attempt}`
  const [state, setState] = useState<State<T>>({ key: '', baseKey: '', data: null, error: null })

  const loadRef = useRef(load)
  const keepRef = useRef(options.keepOnReloadError ?? false)
  useEffect(() => {
    loadRef.current = load
    keepRef.current = options.keepOnReloadError ?? false
  })

  useEffect(() => {
    if (!enabled) return
    let cancelled = false
    loadRef.current().then(
      (data) => !cancelled && setState({ key: fullKey, baseKey: key, data, error: null }),
      (error: unknown) =>
        !cancelled &&
        setState((current) => ({
          key: fullKey,
          baseKey: key,
          data: keepRef.current && current.baseKey === key ? current.data : null,
          error: toApiError(error),
        })),
    )
    return () => {
      cancelled = true
    }
  }, [enabled, fullKey, key])

  const loading = enabled && state.key !== fullKey
  const reload = useCallback(() => setAttempt((n) => n + 1), [])
  const settledError = loading ? null : state.error
  const kept = settledError !== null && state.data !== null
  return {
    data: state.data,
    error: kept ? null : settledError,
    /** Só com `keepOnReloadError`: a última recarga falhou e a tela mostra os dados de antes. */
    refreshError: kept ? settledError : null,
    /** Muda a cada consulta terminada (certa ou errada): serve para rearmar um temporizador. */
    settled: state.key,
    loading,
    reload,
  }
}
