import { useCallback, useEffect, useRef, useState } from 'react'
import { getAnalysis, startAnalysis, stopAnalysis, toApiError } from '../api/client'
import type { AnalysisParams, AnalysisStatus } from '../api/types'
import { POLL_INTERVAL_MS } from './useSync'

/** Durante a análise, intervalo mínimo entre avisos de progresso: reler os erros é caro. */
export const PROGRESS_REFRESH_MS = 10_000

interface UseAnalysisOptions {
  enabled: boolean
  /** Mudar este número relê o estado (ex.: depois de sincronizar, as pendentes mudam). */
  reloadKey: number
  /**
   * Chamada quando há resultados novos: no máximo a cada PROGRESS_REFRESH_MS enquanto roda,
   * e sempre ao terminar ou parar.
   */
  onProgress: (running: boolean) => void
}

const isActive = (status: AnalysisStatus | null) =>
  status?.state === 'running' || status?.state === 'stopping'

const signature = ({ state, started_at, progress }: AnalysisStatus) =>
  [state, started_at, progress?.games_done, progress?.games_failed].join('|')

export function useAnalysis({ enabled, reloadKey, onProgress }: UseAnalysisOptions) {
  const [status, setStatus] = useState<AnalysisStatus | null>(null)
  /** Falha ao falar com o back (a falha da execução vem em status.error). */
  const [requestError, setRequestError] = useState<string | null>(null)
  const [starting, setStarting] = useState(false)
  const [attempt, setAttempt] = useState(0)
  const active = isActive(status)

  /** O que já foi avisado, e quando (0 libera o próximo aviso). */
  const notified = useRef<{ signature: string; at: number } | null>(null)
  const progressRef = useRef(onProgress)
  useEffect(() => {
    progressRef.current = onProgress
  }, [onProgress])

  const apply = useCallback((next: AnalysisStatus) => {
    setStatus(next)
    setRequestError(null)

    const current = signature(next)
    const last = notified.current
    if (!last) {
      // Primeira leitura: a tela acabou de buscar os números.
      notified.current = { signature: current, at: 0 }
      return
    }
    if (current === last.signature) return

    const running = isActive(next)
    if (running) {
      const processed = (next.progress?.games_done ?? 0) + (next.progress?.games_failed ?? 0)
      // Segurado aqui, o aviso sai num dos próximos polls, quando o intervalo passar.
      if (processed === 0 || Date.now() - last.at < PROGRESS_REFRESH_MS) return
    }
    notified.current = { signature: current, at: running ? Date.now() : 0 }
    progressRef.current(running)
  }, [])

  // Ao abrir a página: se já houver uma análise rodando, o polling abaixo é retomado.
  useEffect(() => {
    if (!enabled) return
    let cancelled = false
    getAnalysis().then(
      (next) => !cancelled && apply(next),
      (error: unknown) => !cancelled && setRequestError(toApiError(error).message),
    )
    return () => {
      cancelled = true
    }
  }, [enabled, reloadKey, attempt, apply])

  useEffect(() => {
    if (!active) return
    let cancelled = false
    let timer: ReturnType<typeof setTimeout>

    async function poll() {
      try {
        const next = await getAnalysis()
        if (cancelled) return
        apply(next)
        if (!isActive(next)) return
      } catch {
        if (cancelled) return
        setRequestError('Sem contato com o servidor. Tentando de novo…')
      }
      timer = setTimeout(poll, POLL_INTERVAL_MS)
    }

    timer = setTimeout(poll, POLL_INTERVAL_MS)
    return () => {
      cancelled = true
      clearTimeout(timer)
    }
  }, [active, apply])

  const reread = useCallback(() => setAttempt((n) => n + 1), [])

  const start = useCallback(
    async (params: AnalysisParams) => {
      setStarting(true)
      setRequestError(null)
      try {
        apply(await startAnalysis(params))
      } catch (caught) {
        const error = toApiError(caught)
        if (error.code === 'analysis_in_progress') {
          // Outra aba já pediu: só acompanhar a que está rodando.
          reread()
        } else {
          setRequestError(error.message)
          // Reler atualiza engine.available, que liga o aviso na tela.
          if (error.code === 'engine_not_found') {
            getAnalysis().then(
              (next) => {
                apply(next)
                setRequestError(error.message)
              },
              () => {},
            )
          }
        }
      } finally {
        setStarting(false)
      }
    },
    [apply, reread],
  )

  const stop = useCallback(async () => {
    try {
      apply(await stopAnalysis())
    } catch (error) {
      setRequestError(toApiError(error).message)
    }
  }, [apply])

  return { status, requestError, starting, start, stop, reread }
}
