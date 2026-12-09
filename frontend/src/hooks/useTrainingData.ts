import { useCallback, useEffect, useRef, useState } from 'react'
import type { Generation } from '../api/types'
import { useLiveResource } from './useLiveResource'

export const TRAINING_POLL_MS = 3000
/** Teto do recuo depois de falhas seguidas. */
export const TRAINING_BACKOFF_MAX_MS = 30_000
/** `idle` com pendência é passagem rápida; se durar, para de insistir e pede para o usuário checar. */
export const MAX_IDLE_CHECKS = 10

/** A geração ainda vai mexer nos números? */
export function isGenerating(generation: Generation | undefined): boolean {
  if (!generation) return false
  return generation.state === 'running' || (generation.state === 'idle' && generation.pending > 0)
}

/** Espera antes da próxima tentativa: 3 s, 6 s, 12 s, 24 s e no máximo 30 s. */
export function backoffMs(failures: number): number {
  return Math.min(TRAINING_BACKOFF_MAX_MS, TRAINING_POLL_MS * 2 ** Math.max(0, failures - 1))
}

/** Situação da atualização automática, para as telas não prometerem o que não está acontecendo. */
export interface RefreshStatus {
  /** As consultas estão falhando (os números na tela podem estar velhos). */
  offline: boolean
  /** A geração está em andamento e a tela se atualiza sozinha. */
  live: boolean
  /** Ficou `idle` com pendência por tempo demais: a tela parou de consultar. */
  stalled: boolean
  /** Consulta de novo agora (e volta a acompanhar, se for o caso). */
  retry: () => void
}

/**
 * Como o useLiveResource, mas consulta de novo sozinho enquanto os puzzles estão sendo gerados.
 * Se uma consulta falhar, continua tentando com recuo (3 s, 6 s, 12 s… até 30 s) e avisa
 * que está sem conexão; os dados antigos ficam na tela entre uma consulta e outra.
 */
export function useTrainingData<T extends { generation: Generation }>(
  enabled: boolean,
  key: string,
  load: () => Promise<T>,
) {
  const [version, setVersion] = useState(0)
  const [failures, setFailures] = useState(0)
  const [idleChecks, setIdleChecks] = useState(0)

  // Só conta o resultado das consultas da chave atual.
  const keyRef = useRef(key)
  useEffect(() => {
    keyRef.current = key
    setFailures(0)
    setIdleChecks(0)
  }, [key])

  const tracked = () => {
    const mine = key
    return load().then(
      (data) => {
        if (keyRef.current === mine) setFailures(0)
        return data
      },
      (error: unknown) => {
        if (keyRef.current === mine) setFailures((n) => n + 1)
        throw error
      },
    )
  }
  const resource = useLiveResource(enabled, key, version, tracked)

  const generation = resource.data?.generation
  const generating = isGenerating(generation)
  const waiting = generation?.state === 'idle' && generating
  const stalled = waiting && idleChecks >= MAX_IDLE_CHECKS
  const failing = failures > 0 && resource.data !== null

  useEffect(() => {
    if (generation?.state === 'running') setIdleChecks(0)
  }, [generation?.state, resource.data])

  useEffect(() => {
    if (!enabled || !resource.data) return
    if (!failing && (!generating || stalled)) return
    const timer = setTimeout(
      () => {
        if (waiting && !failing) setIdleChecks((n) => n + 1)
        setVersion((n) => n + 1)
      },
      failing ? backoffMs(failures) : TRAINING_POLL_MS,
    )
    return () => clearTimeout(timer)
  }, [enabled, resource.data, failing, failures, generating, waiting, stalled])

  const { reload } = resource
  const retry = useCallback(() => {
    setIdleChecks(0)
    reload()
  }, [reload])

  const status: RefreshStatus = {
    offline: failing,
    live: generating && !stalled && !failing,
    stalled,
    retry,
  }
  return { ...resource, status }
}
