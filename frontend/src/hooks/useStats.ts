import { useEffect, useState } from 'react'
import { getOpenings, getSummary, toApiError, type ApiError } from '../api/client'
import type { Color, OpeningStat, Summary, TimeClass } from '../api/types'

export interface StatsQuery {
  color?: Color
  from?: string
  time_class?: TimeClass
}

/** O Painel mostra só as mais jogadas; a lista inteira fica em Aberturas. */
export const OPENINGS_LIMIT = 10

interface Stats {
  summary: Summary
  openings: OpeningStat[]
}

interface StatsState {
  /** Qual consulta produziu estes dados; usada para saber se ainda está carregando. */
  key: string
  data: Stats | null
  error: ApiError | null
}

export function useStats(enabled: boolean, query: StatsQuery, reloadKey: number | string) {
  const { color, from, time_class } = query
  const key = JSON.stringify([color, from, time_class, reloadKey])
  const [state, setState] = useState<StatsState>({ key: '', data: null, error: null })

  useEffect(() => {
    if (!enabled) return
    // Descarta respostas de filtros antigos que cheguem atrasadas.
    let cancelled = false
    Promise.all([
      // O resumo não filtra por cor: a tela usa o by_color.
      getSummary({ from, time_class }),
      getOpenings({ color, from, time_class, limit: OPENINGS_LIMIT }),
    ]).then(
      ([summary, { openings }]) => {
        if (!cancelled) setState({ key, data: { summary, openings }, error: null })
      },
      (error: unknown) => {
        if (!cancelled) setState({ key, data: null, error: toApiError(error) })
      },
    )
    return () => {
      cancelled = true
    }
  }, [enabled, key, color, from, time_class])

  const loading = enabled && state.key !== key
  return {
    data: state.data,
    error: loading ? null : state.error,
    loading,
  }
}
