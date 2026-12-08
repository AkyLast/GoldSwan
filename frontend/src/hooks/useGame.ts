import { useCallback, useEffect, useState } from 'react'
import { analyzeGame, getAnalysis, getGame, toApiError, type ApiError } from '../api/client'
import type { GameAnalysisStatus, GameDetail } from '../api/types'
import { POLL_INTERVAL_MS } from './useSync'

const isWaiting = (status?: GameAnalysisStatus) => status === 'queued' || status === 'analyzing'

/** Uma partida e o acompanhamento da análise dela. Use uma instância por id (key). */
export function useGame(id: string, enabled: boolean) {
  const [data, setData] = useState<GameDetail | null>(null)
  const [error, setError] = useState<ApiError | null>(null)
  /** Por que a análise não aconteceu, ou o que impediu o acompanhamento. */
  const [analysisMessage, setAnalysisMessage] = useState<string | null>(null)
  const [requesting, setRequesting] = useState(false)
  /** Esta tela já pediu a partida: se ainda está na fila, é a próxima. */
  const [asked, setAsked] = useState(false)
  const [attempt, setAttempt] = useState(0)
  const waiting = isWaiting(data?.game.analysis_status)

  useEffect(() => {
    if (!enabled) return
    let cancelled = false
    getGame(id).then(
      (next) => {
        if (cancelled) return
        setData(next)
        setError(null)
      },
      (caught: unknown) => !cancelled && setError(toApiError(caught)),
    )
    return () => {
      cancelled = true
    }
  }, [id, enabled, attempt])

  // Também vale ao abrir uma partida que já está na fila.
  useEffect(() => {
    if (!waiting) return
    let cancelled = false
    let timer: ReturnType<typeof setTimeout>

    async function explain(status: GameAnalysisStatus) {
      let reason: string | undefined
      try {
        const analysis = await getAnalysis()
        reason = analysis.error?.message
        if (!reason && analysis.state === 'stopped') {
          reason = 'A análise foi parada antes de terminar esta partida.'
        }
      } catch {
        // Sem o motivo, fica a mensagem genérica abaixo.
      }
      if (cancelled) return
      setAnalysisMessage(
        reason ??
          (status === 'failed' ? 'A análise desta partida falhou.' : 'A partida não foi analisada.'),
      )
    }

    async function poll() {
      try {
        const next = await getGame(id)
        if (cancelled) return
        const status = next.game.analysis_status
        if (status === 'pending' || status === 'failed') {
          // Busca o motivo antes de trocar o estado, que encerra este efeito.
          await explain(status)
          if (!cancelled) setData(next)
          return
        }
        setData(next)
        setAnalysisMessage(null)
        if (!isWaiting(status)) return
      } catch {
        if (cancelled) return
        setAnalysisMessage('Sem contato com o servidor. Tentando de novo…')
      }
      timer = setTimeout(poll, POLL_INTERVAL_MS)
    }

    timer = setTimeout(poll, POLL_INTERVAL_MS)
    return () => {
      cancelled = true
      clearTimeout(timer)
    }
  }, [id, waiting])

  const reload = useCallback(() => {
    setError(null)
    setAttempt((n) => n + 1)
  }, [])

  const gameId = data?.game.id
  const analyze = useCallback(async () => {
    if (gameId === undefined) return
    setRequesting(true)
    setAnalysisMessage(null)
    try {
      const { analysis_status } = await analyzeGame(gameId)
      if (analysis_status === 'done') {
        reload()
      } else {
        setAsked(true)
        setData(
          (current) => current && { ...current, game: { ...current.game, analysis_status } },
        )
      }
    } catch (caught) {
      setAnalysisMessage(toApiError(caught).message)
    } finally {
      setRequesting(false)
    }
  }, [gameId, reload])

  return { data, error, analysisMessage, requesting, asked, analyze, reload }
}
