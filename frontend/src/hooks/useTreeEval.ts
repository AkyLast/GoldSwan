import { useCallback, useEffect, useRef, useState } from 'react'
import { getPositionEvals, toApiError, type ApiError } from '../api/client'
import type { Color, EvalRules, MoveEvalItem, PositionEval, PositionEvals } from '../api/types'
import { GIVE_UP_MS, isSettledMove, positionRules, retryDelay, unsettledMoves } from '../treeEval'

export type TreeEvalPhase = 'idle' | 'polling' | 'done' | 'gave-up' | 'error'

interface State {
  key: string
  position: PositionEval | null
  items: Record<string, MoveEvalItem>
  rules: EvalRules | null
  phase: TreeEvalPhase
  error: ApiError | null
}

const EMPTY: State = { key: '', position: null, items: {}, rules: null, phase: 'idle', error: null }

interface Args {
  color: Color
  /** UCI separados por vírgula; nunca uma FEN. */
  line: string
  /** `eval` de `GET /api/openings/position`; ausente enquanto a posição carrega. */
  initial: PositionEval | undefined
  /** Os lances visíveis, na ordem da tela de cima para baixo, no máximo 12. */
  visible: string[]
}

/** Espera `ms`, ou acaba na hora se for cancelado. */
function wait(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve) => {
    if (signal.aborted) return resolve()
    const timer = setTimeout(done, ms)
    function done() {
      clearTimeout(timer)
      signal.removeEventListener('abort', done)
      resolve()
    }
    signal.addEventListener('abort', done)
  })
}

/**
 * Barra e coluna de avaliação da árvore. Parte do `eval` que veio com a posição e repete
 * `GET /api/openings/position/evals` (a cada `retry_after_ms`) só enquanto houver o que esperar:
 * a posição pendente ou lances visíveis sem resposta definitiva. Para quando `complete` é verdadeiro,
 * ao sair da posição, ao desmontar e depois de 60 s. Respostas de outra posição nunca são aplicadas.
 */
export function useTreeEval({ color, line, initial, visible }: Args) {
  const key = `${color}|${line}`
  const [state, setState] = useState<State>(EMPTY)
  const [attempt, setAttempt] = useState(0)
  const settled = useRef({ key: '', ucis: new Set<string>() })
  // O estado da posição segundo o último /evals, lido pelo laço sem reiniciá-lo a cada resposta.
  const positionStatus = useRef({ key: '', status: '' })

  const own = state.key === key ? state : null
  // O que o /evals trouxe vale mais que um `pending` antigo de /position, mas nunca o contrário.
  const position =
    own?.position && (own.position.status !== 'pending' || !initial || initial.status === 'pending')
      ? own.position
      : (initial ?? null)
  const rules = positionRules(position, own?.rules ?? null)

  const visibleKey = visible.join(',')
  const initialStatus = initial?.status

  useEffect(() => {
    if (!initialStatus || initialStatus === 'unavailable') return
    if (settled.current.key !== key) settled.current = { key, ucis: new Set() }
    if (positionStatus.current.key !== key) positionStatus.current = { key, status: '' }
    if (positionStatus.current.status === 'unavailable') return
    const positionKnown = initialStatus === 'ready' || positionStatus.current.status === 'ready'
    const ucis = visibleKey ? visibleKey.split(',') : []
    if (positionKnown && unsettledMoves(ucis, settled.current.ucis).length === 0) return

    const controller = new AbortController()
    const { signal } = controller
    const started = Date.now()

    const apply = (response: PositionEvals, final: boolean) => {
      positionStatus.current = { key, status: response.position.status }
      for (const item of response.moves) {
        if (isSettledMove(item.eval) || (final && item.eval.status !== 'pending')) settled.current.ucis.add(item.uci)
      }
      setState((current) => {
        const base = current.key === key ? current : { ...EMPTY, key }
        const items = { ...base.items }
        for (const item of response.moves) items[item.uci] = item
        return {
          key,
          position: response.position,
          items,
          rules: positionRules(response.position, base.rules),
          phase: final ? 'done' : 'polling',
          error: null,
        }
      })
    }

    async function run() {
      while (!signal.aborted) {
        const ask = unsettledMoves(ucis, settled.current.ucis)
        let response: PositionEvals
        try {
          response = await getPositionEvals(
            { color, ...(line && { line }), ...(ask.length > 0 && { moves: ask.join(',') }) },
            signal,
          )
        } catch (caught) {
          if (signal.aborted) return
          setState((current) => ({
            ...(current.key === key ? current : { ...EMPTY, key }),
            phase: 'error',
            error: toApiError(caught),
          }))
          return
        }
        if (signal.aborted) return
        apply(response, response.complete)
        if (response.complete) return
        if (Date.now() - started >= GIVE_UP_MS) {
          setState((current) => (current.key === key ? { ...current, phase: 'gave-up' } : current))
          return
        }
        await wait(retryDelay(response.retry_after_ms), signal)
      }
    }
    void run()
    return () => controller.abort()
  }, [key, color, line, visibleKey, initialStatus, attempt])

  const retry = useCallback(() => {
    settled.current = { key: '', ucis: new Set() }
    positionStatus.current = { key: '', status: '' }
    setState(EMPTY)
    setAttempt((n) => n + 1)
  }, [])

  return {
    position,
    items: own?.items ?? {},
    rules,
    phase: own?.phase ?? ('idle' as TreeEvalPhase),
    error: own?.error ?? null,
    retry,
  }
}
