import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { App } from './App'
import type {
  AnalysisStatus,
  GameDetail,
  Summary,
  SyncStatus,
  WorstMove,
} from './api/types'

// react-chessboard só é um visual: captura as options (boardOrientation).
import { Chessboard } from 'react-chessboard'

vi.mock('react-chessboard', () => {
  const calls: any[] = []
  function ChessboardMock(props: any) {
    calls.push(props.options)
    return null
  }
  ;(ChessboardMock as any).calls = calls
  return { Chessboard: ChessboardMock }
})

function lastBoardOrientation(): string | undefined {
  return ((Chessboard as any).calls as any[]).at(-1)?.boardOrientation
}

function jsonResponse(data: unknown, status = 200): Response {
  return new Response(JSON.stringify(data), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

const START_FEN = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1'

const IDLE_SYNC: SyncStatus = {
  state: 'idle',
  started_at: null,
  finished_at: null,
  progress: null,
  error: null,
  last_success_at: null,
}

const IDLE_ANALYSIS: AnalysisStatus = {
  state: 'idle',
  started_at: null,
  finished_at: null,
  params: null,
  progress: null,
  error: null,
  engine: { available: true, version: 'Stockfish 16', depth: 12 },
  pending_games: 0,
}

const SAMPLE_SUMMARY: Summary = {
  total: 3,
  wins: 2,
  draws: 0,
  losses: 1,
  score: 0.67,
  most_played_opening: null,
  by_color: {
    white: { total: 2, wins: 1, draws: 0, losses: 1, score: 0.5, most_played_opening: null },
    black: { total: 1, wins: 1, draws: 0, losses: 0, score: 1, most_played_opening: null },
  },
}

const WORST_MOVE: WorstMove = {
  game: {
    id: 5,
    url: 'https://www.chess.com/game/live/5',
    end_time: '2026-12-03T12:00:00Z',
    color: 'white',
    opponent: 'Dan',
    result: 'loss',
    time_class: 'rapid',
    opening_name: 'Italian Game',
  },
  ply: 10,
  move_number: 5,
  phase: 'opening',
  classification: 'blunder',
  fen_before: START_FEN,
  played: { san: 'e4', uci: 'e2e4' },
  best: { san: 'd4', uci: 'd2d4' },
  win_chance_before: 50,
  win_chance_after: 30,
  win_chance_loss: 20,
}

const GAME_DETAIL_FOR_CRITICAL: GameDetail = {
  game: {
    id: 5,
    url: 'https://www.chess.com/game/live/5',
    end_time: '2026-12-03T12:00:00Z',
    color: 'white',
    opponent: 'Dan',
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
    errors: { inaccuracies: 0, mistakes: 0, blunders: 1 },
  },
  engine: { version: 'Stockfish 16', depth: 12 },
  thresholds: { inaccuracy: 5, mistake: 10, blunder: 20 },
  moves: [],
}

function renderApp(initialPath = '/') {
  return render(
    <MemoryRouter initialEntries={[initialPath]}>
      <App />
    </MemoryRouter>,
  )
}

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('Painel', () => {
  it('mostra o card posição crítica com dados', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url === '/api/health') return jsonResponse({ status: 'ok', username: 'alice' })
      if (url === '/api/sync') return jsonResponse(IDLE_SYNC)
      if (url === '/api/analysis') return jsonResponse(IDLE_ANALYSIS)
      if (url.startsWith('/api/stats/summary')) return jsonResponse(SAMPLE_SUMMARY)
      if (url.startsWith('/api/stats/openings')) return jsonResponse({ openings: [] })
      if (url.startsWith('/api/stats/worst-moves')) {
        return jsonResponse({ thresholds: { inaccuracy: 5, mistake: 10, blunder: 20 }, moves: [WORST_MOVE] })
      }
      if (url === '/api/games/5') return jsonResponse(GAME_DETAIL_FOR_CRITICAL)
      throw new Error(`Unexpected request: ${url}`)
    })
    vi.stubGlobal('fetch', fetchMock)

    renderApp('/')
    await screen.findByText('Posição crítica')
    await screen.findByText(/dos últimos 30 dias/)
    // WORST_MOVE.game.color é 'white': o card mostra o tabuleiro do ponto de vista das brancas
    expect(lastBoardOrientation()).toBe('white')
    expect(screen.getByRole('link', { name: 'Ver na partida' })).toHaveAttribute('href', '/partidas/5?ply=10')
  })

  it.each([
    { stored: null, drawn: 1 },
    { stored: 'off', drawn: 0 },
  ])('a seta da posição crítica obedece "Mostrar setas" (salvo: $stored)', async ({ stored, drawn }) => {
    if (stored) window.localStorage.setItem('treinador.setas', stored)
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input)
        if (url === '/api/health') return jsonResponse({ status: 'ok', username: 'alice' })
        if (url === '/api/sync') return jsonResponse(IDLE_SYNC)
        if (url === '/api/analysis') return jsonResponse(IDLE_ANALYSIS)
        if (url.startsWith('/api/stats/summary')) return jsonResponse(SAMPLE_SUMMARY)
        if (url.startsWith('/api/stats/openings')) return jsonResponse({ openings: [] })
        if (url.startsWith('/api/stats/worst-moves')) {
          return jsonResponse({ thresholds: { inaccuracy: 5, mistake: 10, blunder: 20 }, moves: [WORST_MOVE] })
        }
        if (url === '/api/games/5') return jsonResponse(GAME_DETAIL_FOR_CRITICAL)
        throw new Error(`Unexpected request: ${url}`)
      }),
    )
    renderApp('/')
    await screen.findByText(/dos últimos 30 dias/)
    expect(((Chessboard as any).calls as any[]).at(-1).arrows).toHaveLength(drawn)
    window.localStorage.clear()
  })

  it('o Painel leva às Dicas, que não estão na barra inferior do celular', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url === '/api/health') return jsonResponse({ status: 'ok', username: 'alice' })
      if (url === '/api/sync') return jsonResponse(IDLE_SYNC)
      if (url === '/api/analysis') return jsonResponse(IDLE_ANALYSIS)
      if (url.startsWith('/api/stats/summary')) return jsonResponse(SAMPLE_SUMMARY)
      if (url.startsWith('/api/stats/openings')) return jsonResponse({ openings: [] })
      if (url.startsWith('/api/stats/worst-moves')) return jsonResponse({ thresholds: { inaccuracy: 5, mistake: 10, blunder: 20 }, moves: [] })
      throw new Error(`Unexpected request: ${url}`)
    })
    vi.stubGlobal('fetch', fetchMock)
    renderApp('/')
    const link = await screen.findByRole('link', { name: 'Ver as dicas do treinador' })
    expect(link).toHaveAttribute('href', '/dicas')
  })

  it('card posição crítica mostra o tabuleiro do ponto de vista das PRETAS', async () => {
    const pretas = {
      ...WORST_MOVE,
      game: { ...WORST_MOVE.game, color: 'black' },
    }
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url === '/api/health') return jsonResponse({ status: 'ok', username: 'alice' })
      if (url === '/api/sync') return jsonResponse(IDLE_SYNC)
      if (url === '/api/analysis') return jsonResponse(IDLE_ANALYSIS)
      if (url.startsWith('/api/stats/summary')) return jsonResponse(SAMPLE_SUMMARY)
      if (url.startsWith('/api/stats/openings')) return jsonResponse({ openings: [] })
      if (url.startsWith('/api/stats/worst-moves')) {
        return jsonResponse({ thresholds: { inaccuracy: 5, mistake: 10, blunder: 20 }, moves: [pretas] })
      }
      if (url === '/api/games/5')
        return jsonResponse({ ...GAME_DETAIL_FOR_CRITICAL, game: { ...GAME_DETAIL_FOR_CRITICAL.game, color: 'black' } })
      throw new Error(`Unexpected request: ${url}`)
    })
    vi.stubGlobal('fetch', fetchMock)

    renderApp('/')
    await screen.findByText('Posição crítica')
    await screen.findByText(/você de pretas/)
    expect(lastBoardOrientation()).toBe('black')
  })

  it('card posição crítica repete a consulta sem from quando não há erros recentes', async () => {
    const worstCalls: string[] = []
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url === '/api/health') return jsonResponse({ status: 'ok', username: 'alice' })
      if (url === '/api/sync') return jsonResponse(IDLE_SYNC)
      if (url === '/api/analysis') return jsonResponse(IDLE_ANALYSIS)
      if (url.startsWith('/api/stats/summary')) return jsonResponse(SAMPLE_SUMMARY)
      if (url.startsWith('/api/stats/openings')) return jsonResponse({ openings: [] })
      if (url.startsWith('/api/stats/worst-moves')) {
        worstCalls.push(url)
        return jsonResponse({ thresholds: { inaccuracy: 5, mistake: 10, blunder: 20 }, moves: [] })
      }
      throw new Error(`Unexpected request: ${url}`)
    })
    vi.stubGlobal('fetch', fetchMock)

    renderApp('/')
    await waitFor(() => expect(worstCalls.length).toBeGreaterThanOrEqual(2))
    await screen.findByText('Analise partidas para ver aqui o seu pior lance.')
    expect(worstCalls[0]).toContain('from=')
    expect(worstCalls[1]).not.toContain('from=')
  })

  it('clicar numa abertura da tabela leva à lista de partidas já filtrada', async () => {
    const gamesUrls: string[] = []
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url === '/api/health') return jsonResponse({ status: 'ok', username: 'alice' })
      if (url === '/api/sync') return jsonResponse(IDLE_SYNC)
      if (url === '/api/analysis') return jsonResponse(IDLE_ANALYSIS)
      if (url.startsWith('/api/stats/summary')) return jsonResponse(SAMPLE_SUMMARY)
      if (url.startsWith('/api/stats/openings')) {
        return jsonResponse({
          openings: [
            {
              name: 'Italian Game',
              eco: 'C50',
              color: 'white',
              games: 3,
              wins: 2,
              draws: 1,
              losses: 0,
              score: 0.67,
            },
          ],
        })
      }
      if (url.startsWith('/api/stats/worst-moves')) {
        return jsonResponse({ thresholds: { inaccuracy: 5, mistake: 10, blunder: 20 }, moves: [] })
      }
      if (url.startsWith('/api/games')) {
        gamesUrls.push(url)
        return jsonResponse({
          total: 1,
          limit: 20,
          offset: 0,
          games: [
            {
              id: 7,
              url: 'https://www.chess.com/game/live/7',
              end_time: '2026-12-03T12:00:00Z',
              color: 'white',
              opponent: 'Carol',
              user_rating: 1500,
              opponent_rating: 1500,
              result: 'win',
              time_class: 'rapid',
              time_control: '600',
              rated: true,
              eco: 'C50',
              opening_name: 'Italian Game',
              opening_family: 'Italian Game',
              analysis_status: 'done',
              errors: { inaccuracies: 0, mistakes: 0, blunders: 0 },
            },
          ],
        })
      }
      throw new Error(`Unexpected request: ${url}`)
    })
    vi.stubGlobal('fetch', fetchMock)

    renderApp('/')
    await screen.findByText('Italian Game')
    fireEvent.click(screen.getByRole('link', { name: 'Italian Game' }))
    await waitFor(() => {
      expect(gamesUrls.some((u) => u.includes('opening=Italian+Game') && u.includes('color=white'))).toBe(true)
    })
    await screen.findByText(/Carol/)
  })
})
