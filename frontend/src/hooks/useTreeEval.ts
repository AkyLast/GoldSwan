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
  // Por posição: `halted` (erro ou 60 s) só sai com "Tentar de novo"; `since` é quando a espera começou e só zera
  // quando uma resposta completa, então rolar a tabela não adia a desistência.
  const control = useRef<{ key: string; halted: boolean; since: number | null }>({ key: '', halted: false, since: null })

  const own = state.key === key ? state : null
  // O que o /evals trouxe vale mais que um `pending` antigo de /position, mas nunca o contrário.
  const position =
    own?.position && (own.position.status !== 'pending' || !initial || initial.status === 'pending')
      ? own.position
      : (initial ?? null)
  const rules = positionRules(position, own?.rules ?? null)

  const visibleKey = visible.join(',')
  const initialStatus = initial?.status

  // O laço lê os lances visíveis daqui a cada volta: rolar a tabela nunca o reinicia nem aborta uma chamada em curso.
  const visibleRef = useRef(visible)
  useEffect(() => {
    visibleRef.current = visible
  })
  // Acorda o laço (ou o liga, se estava parado) quando os lances visíveis mudam.
  const nudge = useRef<(() => void) | null>(null)

  useEffect(() => {
    if (!initialStatus || initialStatus === 'unavailable') return
    if (settled.current.key !== key) settled.current = { key, ucis: new Set() }
    if (positionStatus.current.key !== key) positionStatus.current = { key, status: '' }
    if (control.current.key !== key) control.current = { key, halted: false, since: null }
    if (control.current.halted) return
    if (positionStatus.current.status === 'unavailable') return

    const controller = new AbortController()
    const { signal } = controller
    let running = false
    let wake: (() => void) | null = null

    const positionKnown = () => initialStatus === 'ready' || positionStatus.current.status === 'ready'
    const wanted = () => unsettledMoves(visibleRef.current, settled.current.ucis)
    const needed = () => positionStatus.current.status !== 'unavailable' && (!positionKnown() || wanted().length > 0)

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

    const halt = (phase: 'error' | 'gave-up', error: ApiError | null) => {
      control.current.halted = true
      setState((current) => ({
        ...(current.key === key ? current : { ...EMPTY, key }),
        phase,
        error,
      }))
    }

    async function run() {
      if (running) return
      running = true
      if (control.current.since === null) control.current.since = Date.now()
      try {
        while (!signal.aborted && !control.current.halted && needed()) {
          const ask = wanted()
          let response: PositionEvals
          try {
            response = await getPositionEvals(
              { color, ...(line && { line }), ...(ask.length > 0 && { moves: ask.join(',') }) },
              signal,
            )
          } catch (caught) {
            if (!signal.aborted) halt('error', toApiError(caught))
            return
          }
          if (signal.aborted) return
          apply(response, response.complete)
          if (response.complete) {
            control.current.since = null
            if (!needed()) return
            // Só volta já se rolaram lances novos durante a chamada; o resto da espera é a de sempre.
            if (wanted().some((uci) => !ask.includes(uci))) continue
          } else if (Date.now() - (control.current.since ?? Date.now()) >= GIVE_UP_MS) {
            halt('gave-up', null)
            return
          }
          await new Promise<void>((resolve) => {
            const timer = setTimeout(done, retryDelay(response.retry_after_ms))
            function done() {
              clearTimeout(timer)
              signal.removeEventListener('abort', done)
              wake = null
              resolve()
            }
            wake = done
            signal.addEventListener('abort', done)
          })
        }
      } finally {
        running = false
      }
    }

    nudge.current = () => {
      if (running) wake?.()
      else if (!control.current.halted && needed()) void run()
    }
    if (needed()) void run()
    return () => {
      controller.abort()
      nudge.current = null
    }
  }, [key, color, line, initialStatus, attempt])

  useEffect(() => {
    nudge.current?.()
  }, [visibleKey])

  const retry = useCallback(() => {
    settled.current = { key: '', ucis: new Set() }
    positionStatus.current = { key: '', status: '' }
    control.current = { key: '', halted: false, since: null }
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
