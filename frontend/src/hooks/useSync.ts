import { useCallback, useEffect, useRef, useState } from 'react'
import { getSync, startSync, toApiError } from '../api/client'
import type { SyncStatus } from '../api/types'

export const POLL_INTERVAL_MS = 1500

interface UseSyncOptions {
  /** false enquanto não há usuário configurado. */
  enabled: boolean
  /** Mudar este número relê o estado da sincronização. */
  reloadKey: number
  /** Chamada quando uma sincronização que estava rodando termina (com sucesso ou não). */
  onFinished: () => void
}

export function useSync({ enabled, reloadKey, onFinished }: UseSyncOptions) {
  const [status, setStatus] = useState<SyncStatus | null>(null)
  /** Falha ao ler o estado ou ao pedir a sincronização (não é o erro do Chess.com). */
  const [requestError, setRequestError] = useState<string | null>(null)
  const [loaded, setLoaded] = useState(false)
  const [starting, setStarting] = useState(false)
  const running = status?.state === 'running'

  const finishedRef = useRef(onFinished)
  useEffect(() => {
    finishedRef.current = onFinished
  }, [onFinished])

  // Ao abrir a página: se já houver uma sincronização rodando, o polling abaixo é retomado.
  useEffect(() => {
    if (!enabled) return
    let cancelled = false
    getSync()
      .then((next) => {
        if (cancelled) return
        setStatus(next)
        setRequestError(null)
      })
      .catch((error: unknown) => {
        if (!cancelled) setRequestError(toApiError(error).message)
      })
      .finally(() => {
        if (!cancelled) setLoaded(true)
      })
    return () => {
      cancelled = true
    }
  }, [enabled, reloadKey])

  useEffect(() => {
    if (!running) return
    let cancelled = false
    let timer: ReturnType<typeof setTimeout>

    async function poll() {
      try {
        const next = await getSync()
        if (cancelled) return
        setStatus(next)
        setRequestError(null)
        if (next.state !== 'running') {
          finishedRef.current()
          return
        }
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
  }, [running])

  const start = useCallback(async () => {
    setStarting(true)
    setRequestError(null)
    try {
      setStatus(await startSync())
    } catch (caught) {
      const error = toApiError(caught)
      if (error.code !== 'sync_in_progress') {
        setRequestError(error.message)
      } else {
        // Outra aba já pediu: só acompanhar a que está rodando.
        try {
          setStatus(await getSync())
        } catch (again) {
          setRequestError(toApiError(again).message)
        }
      }
    } finally {
      setStarting(false)
    }
  }, [])

  return {
    status,
    requestError,
    syncing: starting || running,
    ready: enabled && loaded,
    start,
  }
}
