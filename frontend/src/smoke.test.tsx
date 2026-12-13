// Rede de segurança permanente: renderiza <App/> em MemoryRouter para TODAS as rotas,
// com fetch simulado coerente com o contrato (docs/API.md). Falha se houver
// console.error/console.warn do React, texto 'undefined'/'NaN'/'[object Object]' na tela,
// ou rota sem h1. Quem criar rota nova (ex.: /jogar) a acrescente no array ROTAS.
import { render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { App } from './App'

const PROIBIDOS = ['undefined', 'NaN', '[object Object]']

function json(data: unknown, status = 200): Response {
  return new Response(JSON.stringify(data), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

const HEALTH = { status: 'ok', username: 'alice' }
const IDLE = { state: 'idle', started_at: null, finished_at: null, progress: null, error: null, last_success_at: null }
const EMPTY_SUMMARY = {
  total: 0, wins: 0, draws: 0, losses: 0, score: null, most_played_opening: null,
  by_color: { white: { total: 0, wins: 0, draws: 0, losses: 0, score: null, most_played_opening: null },
            black: { total: 0, wins: 0, draws: 0, losses: 0, score: null, most_played_opening: null } },
}
const EMPTY_ERRORS = {
  total_games: 0, analyzed_games: 0, failed_games: 0,
  thresholds: { inaccuracy: 5, mistake: 10, blunder: 20 },
  overall: { user_moves: 0, inaccuracies: { count: 0, per_game: null }, mistakes: { count: 0, per_game: null }, blunders: { count: 0, per_game: null } },
  by_phase: { opening: { user_moves: 0, inaccuracies: { count: 0, per_game: null }, mistakes: { count: 0, per_game: null }, blunders: { count: 0, per_game: null } }, middlegame: { user_moves: 0, inaccuracies: { count: 0, per_game: null }, mistakes: { count: 0, per_game: null }, blunders: { count: 0, per_game: null } }, endgame: { user_moves: 0, inaccuracies: { count: 0, per_game: null }, mistakes: { count: 0, per_game: null }, blunders: { count: 0, per_game: null } } },
  by_color: { white: { analyzed_games: 0, user_moves: 0, inaccuracies: { count: 0, per_game: null }, mistakes: { count: 0, per_game: null }, blunders: { count: 0, per_game: null } }, black: { analyzed_games: 0, user_moves: 0, inaccuracies: { count: 0, per_game: null }, mistakes: { count: 0, per_game: null }, blunders: { count: 0, per_game: null } } },
}

// Lista única de rotas do app. Quem criar rota nova (ex.: /jogar) acrescente aqui.
const ROTAS = [
  { path: '/', naoEsperaNaoEncontrada: true },
  { path: '/partidas', naoEsperaNaoEncontrada: true },
  { path: '/partidas/481?ply=6', naoEsperaNaoEncontrada: true },
  { path: '/aberturas', naoEsperaNaoEncontrada: true },
  { path: '/aberturas?view=tree', naoEsperaNaoEncontrada: true },
  { path: '/aberturas?view=ranking', naoEsperaNaoEncontrada: true },
  { path: '/aberturas?view=repertoire', naoEsperaNaoEncontrada: true },
  { path: '/aberturas?view=deviations', naoEsperaNaoEncontrada: true },
  { path: '/treino', naoEsperaNaoEncontrada: true },
  { path: '/treino?view=map', naoEsperaNaoEncontrada: true },
  { path: '/treino?view=stats', naoEsperaNaoEncontrada: true },
  { path: '/treino?puzzle=17', naoEsperaNaoEncontrada: true },
  { path: '/dicas', naoEsperaNaoEncontrada: true },
  { path: '/dicas?view=tips', naoEsperaNaoEncontrada: true },
  { path: '/dicas?view=audit', naoEsperaNaoEncontrada: true },
  { path: '/dicas?view=history', naoEsperaNaoEncontrada: true },
  { path: '/jogar', naoEsperaNaoEncontrada: true },
  { path: '/jogar?line=e2e4,e7e5&ply=1&flip=1', naoEsperaNaoEncontrada: true },
  { path: '/jogar?mode=bot', naoEsperaNaoEncontrada: true },
  { path: '/jogar?mode=bot&level=1320&color=random&clock=5%2B3&undo=1&hint=1&eval=1', naoEsperaNaoEncontrada: true },
  { path: '/qualquer-rota-inexistente', naoEsperaNaoEncontrada: false },
] as const

function stubApi() {
  const calls: { method: string; path: string }[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL) => {
      const url = new URL(String(input), 'http://localhost')
      const call = { method: 'GET', path: url.pathname }
      calls.push(call)
      const p = url.pathname
      if (p === '/api/health') return json(HEALTH)
      if (p === '/api/sync') return json(IDLE)
      if (p === '/api/analysis') return json({ ...IDLE, engine: { available: true, version: 'Stockfish 16', depth: 12 }, pending_games: 0 })
      if (p === '/api/stats/summary') return json(EMPTY_SUMMARY)
      if (p === '/api/stats/openings') return json({ openings: [] })
      if (p === '/api/stats/errors') return json(EMPTY_ERRORS)
      if (p === '/api/stats/worst-moves') return json({ thresholds: EMPTY_ERRORS.thresholds, moves: [] })
      if (p === '/api/games') return json({ total: 0, limit: 20, offset: 0, games: [] })
      if (p.match(/^\/api\/games\/\d+$/)) return json({ game: { id: 481, url: 'https://www.chess.com/game/live/481', end_time: '2026-12-02T20:15:00Z', color: 'white', opponent: 'adv', user_rating: 1500, opponent_rating: 1500, result: 'draw', time_class: 'rapid', time_control: '600', rated: true, eco: null, opening_name: 'Desconhecida', opening_family: 'Desconhecida', analysis_status: 'done', errors: null }, engine: { version: 'Stockfish 16', depth: 12 }, thresholds: EMPTY_ERRORS.thresholds, moves: [] })
      if (p.startsWith('/api/openings/')) {
        if (p === '/api/openings/index') return json({ index: { state: 'idle', total_games: 0, pending_games: 0 } })
        if (p === '/api/openings/ranking') return json({ color: 'white', openings: [], index: { state: 'idle', total_games: 0, pending_games: 0 } })
        if (p === '/api/openings/position') return json({ color: 'white', line: [], fen: 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1', user_to_move: true, in_theory: true, opening: null, stats: { games: 0, wins: 0, draws: 0, losses: 0, score: null, ended_here: 0 }, repertoire_move: null, moves: [], theory_exits: { by_user: 0, by_opponent: 0, none: 0, top: [] }, index: { state: 'idle', total_games: 0, pending_games: 0 } })
        if (p === '/api/openings/position/games') return json({ total: 0, limit: 20, offset: 0, games: [], index: { state: 'idle', total_games: 0, pending_games: 0 } })
        return json({ index: { state: 'idle', total_games: 0, pending_games: 0 } })
      }
      if (p === '/api/repertoire/deviations') return json({ color: 'white', marked_positions: 0, games_reached: 0, total: 0, limit: 20, offset: 0, deviations: [], index: { state: 'idle', total_games: 0, pending_games: 0 } })
      if (p.startsWith('/api/repertoire')) return json({ color: 'white', entries: [], index: { state: 'idle', total_games: 0, pending_games: 0 } })
      if (p === '/api/training/queue') return json({ generation: IDLE, today: '2026-12-09', counts: { due: 0, new_available: 0, new_today: 0, new_per_day: 5 }, items: [] })
      if (p === '/api/training/map') return json({ generation: IDLE, today: '2026-12-09', totals: { puzzles: 0, new: 0, learning: 0, reviewing: 0, mastered: 0, due: 0 }, coverage: { errors: 0, puzzles: 0, discarded: 0 }, unlock: { initial: 5, step: 5, per_solved: 3, new_per_day: 5 }, trails: [] })
      if (p === '/api/training/stats') return json({ generation: IDLE, today: '2026-12-09', reviewed: 0, correct: 0, accuracy: null, streak_days: 0, by_day: [], by_theme: [] })
      if (p.match(/^\/api\/puzzles\/\d+$/)) return json({ generation: IDLE, today: '2026-12-09', thresholds: { inaccuracy: 5, mistake: 10, blunder: 20 }, puzzle: { id: 17, kind: 'own_mistake', game_id: 481, ply: 6, move_number: 3, fen: 'r1bqkbnr/pppp1ppp/2n5/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR b KQkq - 3 3', epd: '', color: 'black', last_move: null, phase: 'opening', theme: 'mate', loss: 52.7, classification: 'blunder', opening: null, locked: false, progress: null }, game: { id: 481, url: 'https://www.chess.com/game/live/481', end_time: '2026-12-02T20:15:00Z', opponent: 'adv', result: 'loss', time_class: 'rapid' }, engine: { version: 'Stockfish 16', depth: 14 } })
      if (p === '/api/puzzles') return json({ generation: IDLE, today: '2026-12-09', thresholds: { inaccuracy: 5, mistake: 10, blunder: 20 }, total: 0, items: [] })
      if (p === '/api/tips/status') return json({ configured: false, problem: 'disabled', provider: 'none', model: null, api_key_set: false, problem_message: null, destination: null, limits: { max_tips: 5, key_positions: 8, timeout_seconds: 120 }, prompt_version: 2, generation: { state: 'idle', step: null, started_at: null, finished_at: null, error: null, message: null, data_may_have_been_sent: null, result: null } })
      if (p === '/api/tips/summary') return json({ hash: 'x', estimated_tokens: 10, empty: false, reason: null, summary: { scope: {}, thresholds: { inaccuracy: 5, mistake: 10, blunder: 20 } }, prompt: { version: 2, system: 's', user_prefix: 'p', max_tips: 5 }, destination: null })
      if (p === '/api/tips') return json({ batch: null, tips: [], generation: { state: 'idle', step: null, started_at: null, finished_at: null, error: null, message: null, data_may_have_been_sent: null, result: null } })
      if (p === '/api/tips/batches') return json({ batches: [] })
      // Qualquer outra rota da API: 200 vazio (banco vazio não é erro)
      if (p.startsWith('/api/')) return json({})
      throw new Error(`Unexpected request: ${p}`)
    }),
  )
  return calls
}

let errosConsole: string[] = []
let avisosConsole: string[] = []

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
  expect(errosConsole).toEqual([])
  expect(avisosConsole).toEqual([])
})

function naoTemTextoProibido() {
  const texto = document.body.textContent ?? ''
  for (const proibido of PROIBIDOS) {
    expect(texto).not.toContain(proibido)
  }
}

describe('Smoke: todas as rotas', () => {
  beforeEach(() => {
    errosConsole = []
    avisosConsole = []
    vi.spyOn(console, 'error').mockImplementation((...args: unknown[]) => { errosConsole.push(String(args.join(' '))) })
    vi.spyOn(console, 'warn').mockImplementation((...args: unknown[]) => { avisosConsole.push(String(args.join(' '))) })
  })

  it.each(ROTAS)('renderiza $path sem erros no console e com h1', async ({ path, naoEsperaNaoEncontrada }) => {
    stubApi()
    render(<MemoryRouter initialEntries={[path]}><App /></MemoryRouter>)

    // h1 obrigatório em toda rota
    const heading = await screen.findByRole('heading', { level: 1 })
    expect(heading).toBeInTheDocument()

    // Não é a página de "não encontrada" (salvo a rota inexistente, que sim deve ser)
    const naoEncontrada = screen.queryByRole('heading', { name: 'Página não encontrada' })
    if (naoEsperaNaoEncontrada) expect(naoEncontrada).not.toBeInTheDocument()

    await waitFor(() => naoTemTextoProibido())
    naoTemTextoProibido()
  })
})

describe('Smoke: servidor recusa o endereço (403 de política)', () => {
  beforeEach(() => {
    errosConsole = []
    avisosConsole = []
    vi.spyOn(console, 'error').mockImplementation((...args: unknown[]) => { errosConsole.push(String(args.join(' '))) })
    vi.spyOn(console, 'warn').mockImplementation((...args: unknown[]) => { avisosConsole.push(String(args.join(' '))) })
  })

  it.each(ROTAS)('$path: sem erros no console e a mensagem do back no lugar de "fora do ar"', async ({ path }) => {
    const message = 'O endereço usado para abrir o app não está liberado. Acrescente o nome em API_ALLOWED_HOSTS.'
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => json({ error: { code: 'forbidden_host', message } }, 403)),
    )
    render(<MemoryRouter initialEntries={[path]}><App /></MemoryRouter>)
    await waitFor(() => expect(screen.getByText('Sem acesso')).toBeInTheDocument())
    if (!path.startsWith('/jogar') && !path.startsWith('/qualquer')) {
      await waitFor(() => expect(screen.getAllByText(/API_ALLOWED_HOSTS/).length).toBeGreaterThan(0))
    }
    expect(document.body.textContent).not.toContain('Servidor fora do ar')
    expect(document.body.textContent).not.toMatch(/falar com o (back-end|servidor)/)
    await waitFor(() => naoTemTextoProibido())
  })
})
