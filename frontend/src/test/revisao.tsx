import { render } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { vi } from 'vitest'
import { App } from '../App'
import type { AnalysisStatus, GameDetail, GameItem, GameMove } from '../api/types'

export const START_FEN = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1'

export const json = (data: unknown, status = 200) =>
  new Response(JSON.stringify(data), { status, headers: { 'Content-Type': 'application/json' } })

export const IDLE_ANALYSIS: AnalysisStatus = {
  state: 'idle',
  started_at: null,
  finished_at: null,
  params: null,
  progress: null,
  error: null,
  engine: { available: true, version: 'Stockfish 16', depth: 12 },
  pending_games: 0,
}

export function gameItem(overrides: Partial<GameItem> = {}): GameItem {
  return {
    id: 1,
    url: 'https://www.chess.com/game/live/1',
    end_time: '2026-12-03T12:00:00Z',
    color: 'white',
    opponent: 'Bob',
    user_rating: 1500,
    opponent_rating: 1480,
    result: 'loss',
    time_class: 'rapid',
    time_control: '600',
    rated: true,
    eco: 'C50',
    opening_name: 'Italian Game',
    opening_family: 'Italian Game',
    analysis_status: 'done',
    errors: { inaccuracies: 0, mistakes: 1, blunders: 0 },
    ...overrides,
  }
}

export function gameMove(overrides: Partial<GameMove> = {}): GameMove {
  const ply = overrides.ply ?? 1
  return {
    ply,
    move_number: Math.floor((ply + 1) / 2),
    color: ply % 2 === 1 ? 'white' : 'black',
    by_user: true,
    san: 'e4',
    uci: 'e2e4',
    fen_before: START_FEN,
    fen_after: 'rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1',
    phase: 'opening',
    eval_before: { cp: 20, mate: null },
    eval_after: { cp: 10, mate: null },
    best: { san: 'd4', uci: 'd2d4' },
    win_chance_before: 50,
    win_chance_after: 45,
    win_chance_loss: 5,
    classification: 'inaccuracy',
    user_win_chance_after: 45,
    ...overrides,
  }
}

export function gameDetail(overrides: Partial<GameDetail> = {}): GameDetail {
  return {
    game: gameItem(),
    engine: { version: 'Stockfish 16', depth: 12 },
    thresholds: { inaccuracy: 5, mistake: 10, blunder: 20 },
    moves: [],
    ...overrides,
  }
}

export function stubGame(detail: GameDetail, extra: Record<string, unknown> = {}) {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL) => {
      const url = new URL(String(input), 'http://localhost')
      const key = url.pathname + url.search
      if (url.pathname === '/api/health') return json({ status: 'ok', username: 'alice' })
      if (url.pathname === `/api/games/${detail.game.id}`) return json(detail)
      if (url.pathname === '/api/analysis') return json(IDLE_ANALYSIS)
      if (key in extra) return json(extra[key])
      if (url.pathname in extra) return json(extra[url.pathname])
      throw new Error(`Unexpected request: ${key}`)
    }),
  )
}

export function renderApp(path = '/') {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  )
}
