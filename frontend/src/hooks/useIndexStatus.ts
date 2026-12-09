import { useCallback, useEffect, useRef, useState } from 'react'
import { getOpeningIndex } from '../api/client'
import type { IndexStatus } from '../api/types'

export const INDEX_POLL_MS = 3000

/**
 * Acompanha o preenchimento do índice de posições. `version` sobe quando os números mudam,
 * para as consultas da tela se atualizarem; `observe` recebe o `index` de cada resposta.
 */
export function useIndexStatus(enabled: boolean) {
  const [index, setIndex] = useState<IndexStatus | null>(null)
  const [version, setVersion] = useState(0)
  const running = index?.state === 'running'

  useEffect(() => {
    if (!enabled) return
    let cancelled = false
    getOpeningIndex().then(
      (next) => !cancelled && setIndex(next.index),
      // Sem este estado, as próprias consultas mostram o erro.
      () => {},
    )
    return () => {
      cancelled = true
    }
  }, [enabled])

  useEffect(() => {
    if (!enabled || !running) return
    let cancelled = false
    let timer: ReturnType<typeof setTimeout>
    async function poll() {
      try {
        const next = await getOpeningIndex()
        if (cancelled) return
        setIndex(next.index)
      } catch {
        if (cancelled) return
      }
      timer = setTimeout(poll, INDEX_POLL_MS)
    }
    timer = setTimeout(poll, INDEX_POLL_MS)
    return () => {
      cancelled = true
      clearTimeout(timer)
    }
  }, [enabled, running])

  const previous = useRef<string | null>(null)
  useEffect(() => {
    if (!index) return
    const signature = `${index.state}:${index.total_games}:${index.pending_games}`
    if (previous.current !== null && previous.current !== signature) setVersion((n) => n + 1)
    previous.current = signature
  }, [index])

  // Só liga o acompanhamento: depois de ligado, os números vêm apenas dele. Assim uma resposta
  // atrasada não o desliga, e cada consulta nova não dispara outra em seguida.
  const observe = useCallback((next: IndexStatus) => {
    setIndex((current) => {
      if (current === null) return next
      return current.state !== 'running' && next.state === 'running' ? next : current
    })
  }, [])

  return { index, version, observe }
}
