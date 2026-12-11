// Apoio dos testes da árvore com o motor (etapa 10): respostas no formato do contrato e uma API falsa.
import { render } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { vi } from 'vitest'
import { App } from '../App'
import type {
  BestMove,
  EvalRules,
  MoveEvalItem,
  Position,
  PositionEval,
  PositionEvalReady,
  PositionEvals,
  TreeMove,
} from '../api/types'

export const json = (data: unknown, status = 200) =>
  new Response(JSON.stringify(data), { status, headers: { 'Content-Type': 'application/json' } })

export const RULES: EvalRules = { best_loss: 0.5, notable_loss: 2 }
const IDLE = { state: 'idle' as const, total_games: 10, pending_games: 0 }

export function treeMove(uci: string, san: string, games = 4): TreeMove {
  return {
    uci,
    san,
    games,
    wins: games,
    draws: 0,
    losses: 0,
    score: games ? 1 : null,
    avg_win_chance: games ? 51 : null,
    analyzed_games: games ? 1 : 0,
    in_theory: true,
    in_repertoire: false,
    opening: null,
  }
}

export function best(rank: number, uci: string, san: string, win_pct: number, loss: number, extra: Partial<BestMove> = {}): BestMove {
  return { rank, uci, san, cp: 20, mate: null, win_pct, loss, best: loss <= RULES.best_loss, ...extra }
}

export function ready(extra: Partial<PositionEvalReady> = {}): PositionEvalReady {
  return {
    status: 'ready',
    pov: 'white',
    cp: 60,
    mate: null,
    win_pct: 55.6,
    depth: 14,
    truncated: false,
    source: 'cache',
    terminal: null,
    best_moves: [
      best(1, 'e2e4', 'e4', 55.6, 0),
      best(2, 'd2d4', 'd4', 55.1, 0.4),
      best(3, 'c2c4', 'c4', 53.2, 2.4),
    ],
    rules: RULES,
    ...extra,
  }
}

export const pending = (): PositionEval => ({
  status: 'pending',
  pov: 'white',
  job: { state: 'queued', queue_position: 1 },
  retry_after_ms: 500,
  rules: RULES,
})

export const unavailable = (): PositionEval => ({
  status: 'unavailable',
  pov: 'white',
  reason: 'engine_not_found',
  message: 'Stockfish não encontrado. A árvore continua funcionando, sem a avaliação do motor.',
})

export function childReady(uci: string, san: string, by_user: boolean, extra: Partial<Extract<MoveEvalItem['eval'], { status: 'ready' }>> = {}): MoveEvalItem {
  return {
    uci,
    san,
    by_user,
    eval: {
      status: 'ready',
      pov: 'white',
      cp: 30,
      mate: null,
      win_pct: 54.4,
      depth: 12,
      truncated: false,
      source: 'engine',
      terminal: null,
      loss: 0,
      best: true,
      ...extra,
    },
  }
}

export const childPending = (uci: string, san: string): MoveEvalItem => ({
  uci,
  san,
  by_user: true,
  eval: { status: 'pending', pov: 'white', job: null, retry_after_ms: 500 },
})

export function evals(position: PositionEval, moves: MoveEvalItem[], complete = true): PositionEvals {
  return {
    color: 'white',
    line: [],
    position,
    moves,
    complete,
    ...(complete ? {} : { retry_after_ms: 500 }),
  }
}

export function treePosition(eval_: PositionEval | undefined, moves: TreeMove[], overrides: Partial<Position> = {}): Position {
  return {
    color: 'white',
    line: [],
    fen: 'start',
    user_to_move: true,
    in_theory: true,
    opening: null,
    stats: { games: 8, wins: 8, draws: 0, losses: 0, score: 1, ended_here: 0 },
    repertoire_move: null,
    ...(eval_ && { eval: eval_ }),
    moves,
    theory_exits: { by_user: 0, by_opponent: 0, none: 0, top: [] },
    index: IDLE,
    ...overrides,
  }
}

export const THREE_MOVES = [treeMove('e2e4', 'e4', 5), treeMove('d2d4', 'd4', 3), treeMove('a2a3', 'a3', 0)]

export interface ApiCall {
  path: string
  params: URLSearchParams
  url: string
}

/** Simula a API da árvore: `position` e `evalsFor` decidem as respostas; o resto é o mínimo da tela. */
export function stubTreeApi(options: {
  position: (call: ApiCall) => Position | Response
  evalsFor?: (call: ApiCall, nth: number) => PositionEvals | Response
}) {
  const calls: ApiCall[] = []
  let evalsCount = 0
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL) => {
      const url = new URL(String(input), 'http://localhost')
      const call: ApiCall = { path: url.pathname, params: url.searchParams, url: String(input) }
      calls.push(call)
      if (call.path === '/api/health') return json({ status: 'ok', username: 'alice' })
      if (call.path === '/api/openings/index') return json({ index: IDLE })
      if (call.path === '/api/openings/position') {
        const result = options.position(call)
        return result instanceof Response ? result : json(result)
      }
      if (call.path === '/api/openings/position/evals') {
        evalsCount += 1
        const result = options.evalsFor?.(call, evalsCount)
        if (!result) throw new Error('Unexpected /evals request')
        return result instanceof Response ? result : json(result)
      }
      if (call.path === '/api/openings/position/games') {
        return json({ total: 0, limit: 20, offset: 0, games: [], index: IDLE })
      }
      throw new Error(`Unexpected request: ${input}`)
    }),
  )
  return { calls, evalsCalls: () => calls.filter((c) => c.path === '/api/openings/position/evals') }
}

export function renderTree(path = '/aberturas?color=white&line=') {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  )
}
