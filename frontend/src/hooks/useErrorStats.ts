import { useCallback, useEffect, useRef, useState } from 'react'
import { getErrorStats, toApiError } from '../api/client'
import type { ErrorStats, TimeClass } from '../api/types'

interface ErrorStatsState {
  key: string
  data: ErrorStats | null
  error: string | null
}

/**
 * Estatísticas de erros. `refreshKey` atualiza em segundo plano (durante a análise),
 * sem apagar os números que já estão na tela.
 */
export function useErrorStats(
  enabled: boolean,
  { from, time_class }: { from?: string; time_class?: TimeClass },
  refreshKey: string,
) {
  const key = JSON.stringify([from, time_class])
  const [state, setState] = useState<ErrorStatsState>({ key: '', data: null, error: null })
  const [attempt, setAttempt] = useState(0)
  // Ordem dos pedidos: uma resposta lenta não pode sobrescrever outra mais nova.
  const requests = useRef({ key: '', sent: 0, applied: 0 })

  useEffect(() => {
    if (!enabled) return
    const tracker = requests.current
    const id = ++tracker.sent
    tracker.key = key
    // Não cancelamos os pedidos do mesmo filtro: com progresso frequente, nenhum chegaria à tela.
    const isStale = () => tracker.key !== key || id < tracker.applied

    getErrorStats({ from, time_class }).then(
      (data) => {
        if (isStale()) return
        tracker.applied = id
        setState({ key, data, error: null })
      },
      (error: unknown) => {
        if (isStale()) return
        tracker.applied = id
        const message = toApiError(error).message
        setState((previous) => ({
          key,
          data: previous.key === key ? previous.data : null,
          error: message,
        }))
      },
    )
  }, [enabled, key, from, time_class, refreshKey, attempt])

  const current = state.key === key
  const retry = useCallback(() => setAttempt((n) => n + 1), [])
  return {
    data: current ? state.data : null,
    error: current ? state.error : null,
    retry,
  }
}
