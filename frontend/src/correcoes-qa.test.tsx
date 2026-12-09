// Correções vindas da verificação de QA das etapas 1 a 4 (M2, M3, M4, M5, B1 a B3, D1, D5).
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, useLocation } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { App } from './App'
import type { GameDetail, GameItem, GameMove, IndexStatus } from './api/types'
import { WinChart } from './components/WinChart'

vi.mock('react-chessboard', () => ({ Chessboard: () => null }))

const IDLE: IndexStatus = { state: 'idle', total_games: 10, pending_games: 0 }
const START = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1'

const json = (data: unknown, status = 200) =>
  new Response(JSON.stringify(data), { status, headers: { 'Content-Type': 'application/json' } })

interface Call {
  path: string
  params: URLSearchParams
}
type Handler = (call: Call) => unknown

function stubApi(handler: Handler = () => undefined) {
  const calls: Call[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL) => {
      const url = new URL(String(input), 'http://localhost')
      const call = { path: url.pathname, params: url.searchParams }
      calls.push(call)
      const custom = await handler(call)
      if (custom instanceof Response) return custom
      if (custom !== undefined) return json(custom)
      if (call.path === '/api/health') return json({ status: 'ok', username: 'alice' })
      if (call.path === '/api/openings/index') return json({ index: IDLE })
      if (call.path === '/api/sync') return json(SYNC_IDLE)
      if (call.path === '/api/analysis') return json(ANALYSIS_IDLE)
      if (call.path === '/api/stats/summary') return json(SUMMARY)
      if (call.path === '/api/stats/openings') return json({ openings: [] })
      if (call.path === '/api/stats/errors') return json(ERRORS)
      if (call.path === '/api/stats/worst-moves') return json({ thresholds: ERRORS.thresholds, moves: [] })
      throw new Error(`Unexpected request: ${input}`)
    }),
  )
  return calls
}

const SYNC_IDLE = {
  state: 'idle',
  started_at: null,
  finished_at: null,
  progress: null,
  error: null,
  last_success_at: null,
}
const ANALYSIS_IDLE = {
  state: 'idle',
  started_at: null,
  finished_at: null,
  params: null,
  progress: null,
  error: null,
  engine: { available: true, version: 'Stockfish 16', depth: 12 },
  pending_games: 0,
}
const RECORD = { total: 3, wins: 2, draws: 0, losses: 1, score: 0.67, most_played_opening: null }
const SUMMARY = { ...RECORD, by_color: { white: RECORD, black: RECORD } }
const COUNT = { count: 0, per_game: null }
const COUNTS = { user_moves: 0, inaccuracies: COUNT, mistakes: COUNT, blunders: COUNT }
const ERRORS = {
  total_games: 3,
  analyzed_games: 0,
  failed_games: 0,
  thresholds: { inaccuracy: 5, mistake: 10, blunder: 20 },
  overall: COUNTS,
  by_phase: { opening: COUNTS, middlegame: COUNTS, endgame: COUNTS },
  by_color: {
    white: { ...COUNTS, analyzed_games: 0 },
    black: { ...COUNTS, analyzed_games: 0 },
  },
}

let location = ''
function Probe() {
  const current = useLocation()
  location = current.pathname + current.search
  return null
}

function renderApp(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
      <Probe />
    </MemoryRouter>,
  )
}

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

function gameItem(id: number, overrides: Partial<GameItem> = {}): GameItem {
  return {
    id,
    url: `https://www.chess.com/game/live/${id}`,
    end_time: '2026-12-03T12:00:00Z',
    color: 'white',
    opponent: 'Dan',
    user_rating: 1500,
    opponent_rating: 1480,
    result: 'win',
    time_class: 'rapid',
    time_control: '600',
    rated: true,
    eco: 'C50',
    opening_name: 'Italian Game',
    opening_family: 'Italian Game',
    analysis_status: 'pending',
    errors: null,
    ...overrides,
  }
}

describe('M2: filtros do Painel na URL', () => {
  it('lê os filtros da URL e os escreve ao mudar', async () => {
    const calls = stubApi()
    renderApp('/?color=black&period=90&time_class=blitz')

    expect(await screen.findByLabelText('Cor')).toHaveValue('black')
    expect(screen.getByLabelText('Período')).toHaveValue('90')
    expect(screen.getByLabelText('Controle de tempo')).toHaveValue('blitz')
    await waitFor(() => {
      const openings = calls.find((c) => c.path === '/api/stats/openings')!
      expect(openings.params.get('color')).toBe('black')
      expect(openings.params.get('time_class')).toBe('blitz')
      expect(openings.params.get('from')).toMatch(/^\d{4}-\d{2}-\d{2}$/)
    })

    fireEvent.change(screen.getByLabelText('Cor'), { target: { value: 'white' } })
    expect(location).toBe('/?color=white&period=90&time_class=blitz')
    fireEvent.change(screen.getByLabelText('Período'), { target: { value: 'all' } })
    fireEvent.change(screen.getByLabelText('Controle de tempo'), { target: { value: '' } })
    fireEvent.change(screen.getByLabelText('Cor'), { target: { value: '' } })
    expect(location).toBe('/')
  })

  it('ignora valores inválidos na URL', async () => {
    stubApi()
    renderApp('/?color=green&period=7&time_class=chess960')
    expect(await screen.findByLabelText('Cor')).toHaveValue('')
    expect(screen.getByLabelText('Período')).toHaveValue('all')
    expect(screen.getByLabelText('Controle de tempo')).toHaveValue('')
  })
})

describe('M4: tabela do Painel', () => {
  it('pede só as 10 mais jogadas, mostra a cor sob o nome e linka para todas', async () => {
    const calls = stubApi((call) => {
      if (call.path !== '/api/stats/openings') return undefined
      return {
        openings: Array.from({ length: 10 }, (_, i) => ({
          name: `Abertura ${i}`,
          eco: null,
          color: i % 2 ? 'black' : 'white',
          games: 20 - i,
          wins: 1,
          draws: 0,
          losses: 0,
          score: 0.5,
        })),
      }
    })
    renderApp('/?color=black&time_class=rapid')

    const link = await screen.findByRole('link', { name: 'Ver todas as aberturas' })
    expect(link).toHaveAttribute('href', '/aberturas?color=black&time_class=rapid')
    expect(calls.find((c) => c.path === '/api/stats/openings')!.params.get('limit')).toBe('10')
    expect(screen.getByText('Mostrando as 10 aberturas mais jogadas.')).toBeInTheDocument()
    // Em tela estreita a coluna Cor some; o nome carrega a cor (CSS lê data-color).
    expect(screen.getByRole('rowheader', { name: 'Abertura 1' })).toHaveAttribute('data-color', 'Pretas')
  })
})

describe('M3: preenchimento do índice no Painel e em Partidas', () => {
  it('avisa no Painel e recarrega as aberturas quando o preenchimento termina', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    let index: IndexStatus = { state: 'running', total_games: 10, pending_games: 4 }
    let name = 'Desconhecida'
    const calls = stubApi((call) => {
      if (call.path === '/api/openings/index') return { index }
      if (call.path === '/api/stats/openings') {
        return {
          openings: [
            { name, eco: null, color: 'white', games: 3, wins: 1, draws: 1, losses: 1, score: 0.5 },
          ],
        }
      }
      return undefined
    })
    renderApp('/')

    expect(await screen.findByText('Preparando suas aberturas…')).toBeInTheDocument()
    expect(await screen.findByRole('link', { name: 'Desconhecida' })).toBeInTheDocument()

    index = { state: 'idle', total_games: 10, pending_games: 0 }
    name = 'Sicilian Defense'
    await act(() => vi.advanceTimersByTimeAsync(3100))
    expect(await screen.findByRole('link', { name: 'Sicilian Defense' })).toBeInTheDocument()
    expect(screen.queryByText('Preparando suas aberturas…')).not.toBeInTheDocument()
    expect(calls.filter((c) => c.path === '/api/stats/openings').length).toBeGreaterThanOrEqual(2)
  })

  it('avisa em Partidas e recarrega a lista quando o preenchimento termina', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    let index: IndexStatus = { state: 'running', total_games: 10, pending_games: 4 }
    let opening = 'Desconhecida'
    stubApi((call) => {
      if (call.path === '/api/openings/index') return { index }
      if (call.path === '/api/openings') return { openings: [] }
      if (call.path === '/api/stats/openings') return { openings: [] }
      if (call.path === '/api/games') {
        return { total: 1, limit: 20, offset: 0, games: [gameItem(1, { opening_name: opening })] }
      }
      return undefined
    })
    renderApp('/partidas')

    expect(await screen.findByText('Preparando suas aberturas…')).toBeInTheDocument()
    expect(await screen.findByText('Desconhecida')).toBeInTheDocument()

    index = { state: 'idle', total_games: 10, pending_games: 0 }
    opening = 'Italian Game'
    await act(() => vi.advanceTimersByTimeAsync(3100))
    expect(await screen.findByText('Italian Game')).toBeInTheDocument()
    expect(screen.queryByText('Preparando suas aberturas…')).not.toBeInTheDocument()
  })
})

describe('B1: página fora do intervalo', () => {
  it('Partidas leva à última página, trocando a entrada do histórico', async () => {
    stubApi((call) => {
      if (call.path !== '/api/games') return undefined
      const offset = Number(call.params.get('offset'))
      return {
        total: 45,
        limit: 20,
        offset,
        games: offset < 45 ? [gameItem(offset + 1)] : [],
      }
    })
    renderApp('/partidas?page=9999')

    await waitFor(() => expect(location).toBe('/partidas?page=3'))
    expect(await screen.findByText(/página 3 de 3/)).toBeInTheDocument()
    expect(screen.queryByText(/9999/)).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Próxima' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Anterior' })).toBeEnabled()
  })

  it('Desvios leva à última página', async () => {
    stubApi((call) => {
      if (call.path !== '/api/repertoire/deviations') return undefined
      return {
        color: 'white',
        marked_positions: 1,
        games_reached: 45,
        total: 45,
        limit: 20,
        offset: Number(call.params.get('offset')),
        deviations: [],
        index: IDLE,
      }
    })
    renderApp('/aberturas?color=white&view=deviations&page=999')

    await waitFor(() => expect(location).toBe('/aberturas?color=white&view=deviations&page=3'))
    expect(await screen.findByText('Página 3 de 3')).toBeInTheDocument()
  })
})

function move(ply: number): GameMove {
  return {
    ply,
    move_number: Math.ceil(ply / 2),
    color: ply % 2 ? 'white' : 'black',
    by_user: true,
    san: 'e4',
    uci: 'e2e4',
    fen_before: START,
    fen_after: START,
    phase: 'opening',
    eval_before: null,
    eval_after: null,
    best: null,
    win_chance_before: 50,
    win_chance_after: 50,
    win_chance_loss: 0,
    classification: null,
    user_win_chance_after: 50,
  }
}

function stubGame(moves: GameMove[]) {
  const detail: GameDetail = {
    game: gameItem(443, { analysis_status: 'done', errors: { inaccuracies: 0, mistakes: 0, blunders: 0 } }),
    engine: { version: 'Stockfish 16', depth: 12 },
    thresholds: { inaccuracy: 5, mistake: 10, blunder: 20 },
    moves,
  }
  return stubApi((call) => (call.path === '/api/games/443' ? detail : undefined))
}

describe('B2: ?ply= normalizado na URL', () => {
  it.each([
    ['999', '/partidas/443?ply=4'],
    ['abc', '/partidas/443'],
    ['-1', '/partidas/443'],
    ['3.5', '/partidas/443'],
    ['0', '/partidas/443'],
  ])('ply=%s vira %s', async (ply, expected) => {
    stubGame([1, 2, 3, 4].map(move))
    renderApp(`/partidas/443?ply=${ply}`)
    await waitFor(() => expect(location).toBe(expected))
  })

  it('mantém um ply válido como está', async () => {
    stubGame([1, 2, 3, 4].map(move))
    renderApp('/partidas/443?ply=2')
    await screen.findByRole('heading', { name: /Dan/ })
    expect(location).toBe('/partidas/443?ply=2')
  })
})

describe('B3: id de partida inválido não chama a API', () => {
  it.each(['abc', '1e3', '443abc', '0', '-5'])('/partidas/%s', async (id) => {
    const calls = stubApi()
    renderApp(`/partidas/${id}`)
    expect(await screen.findByText('Partida não encontrada')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Voltar para as partidas/ })).toBeInTheDocument()
    expect(calls.some((c) => c.path.startsWith('/api/games'))).toBe(false)
  })

  it('um id numérico que a API não conhece continua mostrando "não encontrada"', async () => {
    stubApi((call) =>
      call.path === '/api/games/99999'
        ? json({ error: { code: 'game_not_found', message: 'Partida não encontrada.' } }, 404)
        : undefined,
    )
    renderApp('/partidas/99999')
    expect(await screen.findByText('Partida não encontrada')).toBeInTheDocument()
  })
})

describe('D1: gráfico', () => {
  it('o marcador do ply 0 não cobre o rótulo "50%" do eixo', () => {
    const { container } = render(<WinChart moves={[move(1), move(2)]} selectedPly={0} />)
    const label = [...container.querySelectorAll('text')].find((t) => t.textContent === '50%')!
    const circle = container.querySelector('circle.chart-selected')!
    const labelEnd = Number(label.getAttribute('x')) // textAnchor="end"
    const circleStart = Number(circle.getAttribute('cx')) - Number(circle.getAttribute('r'))
    expect(circleStart).toBeGreaterThanOrEqual(labelEnd)
  })
})
