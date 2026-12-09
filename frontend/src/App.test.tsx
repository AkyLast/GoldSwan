import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { App } from './App'
import type { AnalysisStatus, ErrorStats, Openings, Summary, SyncStatus } from './api/types'

function jsonResponse(data: unknown, status = 200): Response {
  return new Response(JSON.stringify(data), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

const EMPTY_SUMMARY: Summary = {
  total: 0,
  wins: 0,
  draws: 0,
  losses: 0,
  score: null,
  most_played_opening: null,
  by_color: {
    white: { total: 0, wins: 0, draws: 0, losses: 0, score: null, most_played_opening: null },
    black: { total: 0, wins: 0, draws: 0, losses: 0, score: null, most_played_opening: null },
  },
}

const SAMPLE_SUMMARY: Summary = {
  total: 10,
  wins: 6,
  draws: 2,
  losses: 2,
  score: 0.7,
  most_played_opening: { name: 'Sicilian Defense', games: 6 },
  by_color: {
    white: {
      total: 4,
      wins: 2,
      draws: 1,
      losses: 1,
      score: 0.625,
      most_played_opening: { name: 'Italian Game', games: 4 },
    },
    black: {
      total: 6,
      wins: 4,
      draws: 1,
      losses: 1,
      score: 0.75,
      most_played_opening: { name: 'Sicilian Defense', games: 6 },
    },
  },
}

const SAMPLE_OPENINGS: Openings = {
  openings: [
    {
      name: 'Sicilian Defense',
      eco: 'B20',
      color: 'black',
      games: 6,
      wins: 4,
      draws: 1,
      losses: 1,
      score: 0.75,
    },
    {
      name: 'Italian Game',
      eco: 'C50',
      color: 'white',
      games: 4,
      wins: 2,
      draws: 1,
      losses: 1,
      score: 0.625,
    },
  ],
}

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

const EMPTY_ERRORS: ErrorStats = {
  total_games: 0,
  analyzed_games: 0,
  failed_games: 0,
  thresholds: { inaccuracy: 5, mistake: 10, blunder: 20 },
  overall: {
    user_moves: 0,
    inaccuracies: { count: 0, per_game: null },
    mistakes: { count: 0, per_game: null },
    blunders: { count: 0, per_game: null },
  },
  by_phase: {
    opening: {
      user_moves: 0,
      inaccuracies: { count: 0, per_game: null },
      mistakes: { count: 0, per_game: null },
      blunders: { count: 0, per_game: null },
    },
    middlegame: {
      user_moves: 0,
      inaccuracies: { count: 0, per_game: null },
      mistakes: { count: 0, per_game: null },
      blunders: { count: 0, per_game: null },
    },
    endgame: {
      user_moves: 0,
      inaccuracies: { count: 0, per_game: null },
      mistakes: { count: 0, per_game: null },
      blunders: { count: 0, per_game: null },
    },
  },
  by_color: {
    white: {
      analyzed_games: 0,
      user_moves: 0,
      inaccuracies: { count: 0, per_game: null },
      mistakes: { count: 0, per_game: null },
      blunders: { count: 0, per_game: null },
    },
    black: {
      analyzed_games: 0,
      user_moves: 0,
      inaccuracies: { count: 0, per_game: null },
      mistakes: { count: 0, per_game: null },
      blunders: { count: 0, per_game: null },
    },
  },
}

const SAMPLE_ERRORS: ErrorStats = {
  total_games: 10,
  analyzed_games: 4,
  failed_games: 1,
  thresholds: { inaccuracy: 5, mistake: 10, blunder: 20 },
  overall: {
    user_moves: 120,
    inaccuracies: { count: 8, per_game: 2 },
    mistakes: { count: 4, per_game: 1 },
    blunders: { count: 6, per_game: 1.5 },
  },
  by_phase: {
    opening: {
      user_moves: 40,
      inaccuracies: { count: 2, per_game: 0.5 },
      mistakes: { count: 1, per_game: 0.25 },
      blunders: { count: 1, per_game: 0.25 },
    },
    middlegame: {
      user_moves: 50,
      inaccuracies: { count: 4, per_game: 1 },
      mistakes: { count: 2, per_game: 0.5 },
      blunders: { count: 3, per_game: 0.75 },
    },
    endgame: {
      user_moves: 30,
      inaccuracies: { count: 2, per_game: 0.5 },
      mistakes: { count: 1, per_game: 0.25 },
      blunders: { count: 2, per_game: 0.5 },
    },
  },
  by_color: {
    white: {
      analyzed_games: 2,
      user_moves: 60,
      inaccuracies: { count: 3, per_game: 1.5 },
      mistakes: { count: 2, per_game: 1 },
      blunders: { count: 2, per_game: 1 },
    },
    black: {
      analyzed_games: 2,
      user_moves: 60,
      inaccuracies: { count: 5, per_game: 2.5 },
      mistakes: { count: 2, per_game: 1 },
      blunders: { count: 4, per_game: 2 },
    },
  },
}

function renderApp(initialPath = '/') {
  return render(
    <MemoryRouter initialEntries={[initialPath]}>
      <App />
    </MemoryRouter>,
  )
}

function getOpeningsTable() {
  return within(screen.getByRole('region', { name: 'Tabela de aberturas' })).getByRole('table')
}

function getErrorsTable() {
  return screen.getByRole('table', { name: 'Imprecisões, erros e capivaradas por fase da partida' })
}

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('App', () => {
  it('mostra erro de servidor fora do ar e permite tentar de novo', async () => {
    let healthy = false
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url === '/api/health') {
        if (!healthy) throw new TypeError('Failed to fetch')
        return jsonResponse({ status: 'ok', username: null })
      }
      throw new Error(`Unexpected request: ${url}`)
    })
    vi.stubGlobal('fetch', fetchMock)

    renderApp()

    expect(await screen.findByRole('alert')).toHaveTextContent('Servidor fora do ar')
    expect(screen.getByText('Sem conexão')).toBeInTheDocument()

    healthy = true
    fireEvent.click(screen.getByRole('button', { name: 'Tentar de novo' }))

    expect(await screen.findByText('Usuário não configurado')).toBeInTheDocument()
  })

  it('mostra aviso de usuário não configurado e mantém sincronização desabilitada', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url === '/api/health') return jsonResponse({ status: 'ok', username: null })
      throw new Error(`Unexpected request: ${url}`)
    })
    vi.stubGlobal('fetch', fetchMock)

    renderApp()

    expect(await screen.findByText('Usuário não configurado')).toBeInTheDocument()
    expect(screen.getByText('Sem usuário')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Sincronizar partidas' })).toBeDisabled()
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })

  it('mostra estado de banco vazio antes e depois de sincronizar sem partidas', async () => {
    let lastSuccessAt: string | null = null
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url === '/api/health') return jsonResponse({ status: 'ok', username: 'alice' })
      if (url === '/api/sync') return jsonResponse({ ...IDLE_SYNC, last_success_at: lastSuccessAt })
      if (url === '/api/analysis') return jsonResponse(IDLE_ANALYSIS)
      if (url === '/api/stats/summary') return jsonResponse(EMPTY_SUMMARY)
      if (url.startsWith('/api/stats/openings')) return jsonResponse({ openings: [] })
      if (url.startsWith('/api/stats/errors')) return jsonResponse(EMPTY_ERRORS)
      throw new Error(`Unexpected request: ${url}`)
    })
    vi.stubGlobal('fetch', fetchMock)

    const view = renderApp()
    expect(await screen.findByText('Nenhuma partida por aqui ainda')).toBeInTheDocument()
    expect(
      screen.getByText('Clique em “Sincronizar partidas” para baixar o seu histórico do Chess.com.'),
    ).toBeInTheDocument()
    expect(screen.getByText('Analise partidas para ver onde você mais erra.')).toBeInTheDocument()

    view.unmount()
    lastSuccessAt = '2026-12-08T12:00:00Z'
    renderApp()
    expect(
      await screen.findByText(
        'A sincronização não encontrou partidas de xadrez padrão para este usuário.',
      ),
    ).toBeInTheDocument()
  })

  it('executa sincronização com polling até concluir e recarrega as estatísticas', async () => {
    vi.useFakeTimers()

    let syncGetCount = 0
    let summaryData = EMPTY_SUMMARY
    let openingsData: Openings = { openings: [] }

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      const method = init?.method ?? 'GET'
      if (url === '/api/health') return jsonResponse({ status: 'ok', username: 'alice' })
      if (url === '/api/analysis') return jsonResponse(IDLE_ANALYSIS)
      if (url.startsWith('/api/stats/errors')) return jsonResponse(EMPTY_ERRORS)
      if (url === '/api/sync' && method === 'GET') {
        syncGetCount += 1
        if (syncGetCount === 1) return jsonResponse(IDLE_SYNC)
        if (syncGetCount === 2) {
          return jsonResponse({
            state: 'running',
            started_at: '2026-12-08T14:30:00Z',
            finished_at: null,
            progress: {
              months_total: 2,
              months_done: 1,
              current_month: '2026-12',
              games_added: 4,
              games_ignored: 1,
            },
            error: null,
            last_success_at: null,
          } satisfies SyncStatus)
        }
        summaryData = SAMPLE_SUMMARY
        openingsData = SAMPLE_OPENINGS
        return jsonResponse({
          state: 'completed',
          started_at: '2026-12-08T14:30:00Z',
          finished_at: '2026-12-08T14:30:05Z',
          progress: {
            months_total: 2,
            months_done: 2,
            current_month: null,
            games_added: 10,
            games_ignored: 1,
          },
          error: null,
          last_success_at: '2026-12-08T14:30:05Z',
        } satisfies SyncStatus)
      }
      if (url === '/api/sync' && method === 'POST') {
        return jsonResponse(
          {
            state: 'running',
            started_at: '2026-12-08T14:30:00Z',
            finished_at: null,
            progress: {
              months_total: null,
              months_done: 0,
              current_month: null,
              games_added: 0,
              games_ignored: 0,
            },
            error: null,
            last_success_at: null,
          } satisfies SyncStatus,
          202,
        )
      }
      if (url === '/api/stats/summary') return jsonResponse(summaryData)
      if (url.startsWith('/api/stats/openings')) return jsonResponse(openingsData)
      throw new Error(`Unexpected request: ${method} ${url}`)
    })
    vi.stubGlobal('fetch', fetchMock)

    renderApp()

    await act(async () => {
      await Promise.resolve()
      await Promise.resolve()
    })

    const syncButton = screen.getByRole('button', { name: 'Sincronizar partidas' })
    expect(syncButton).toBeEnabled()

    await act(async () => {
      fireEvent.click(syncButton)
      await Promise.resolve()
    })

    expect(screen.getByText('Sincronizando partidas…')).toBeInTheDocument()
    expect(screen.getByText(/Buscando a lista de meses/)).toBeInTheDocument()

    // Primeiro poll (1500ms) -> 1 de 2 meses, Baixando 12/2026
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1500)
    })
    expect(screen.getByText(/1 de 2 meses/)).toBeInTheDocument()
    expect(screen.getByText(/Baixando 12\/2026/)).toBeInTheDocument()

    // Segundo poll (1500ms) -> completed e recarrega stats
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1500)
    })
    expect(screen.getByText('Sincronização concluída')).toBeInTheDocument()
    expect(screen.getByText('10 partidas novas, 1 ignorada.')).toBeInTheDocument()
    expect(getOpeningsTable()).toBeInTheDocument()
    expect(screen.getAllByText('Sicilian Defense').length).toBeGreaterThan(0)
  })

  it('exibe erro quando a sincronização falha no Chess.com', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      const method = init?.method ?? 'GET'
      if (url === '/api/health') return jsonResponse({ status: 'ok', username: 'alice' })
      if (url === '/api/analysis') return jsonResponse(IDLE_ANALYSIS)
      if (url.startsWith('/api/stats/errors')) return jsonResponse(EMPTY_ERRORS)
      if (url === '/api/sync' && method === 'GET') {
        return jsonResponse({
          state: 'failed',
          started_at: '2026-12-08T14:30:00Z',
          finished_at: '2026-12-08T14:30:02Z',
          progress: {
            months_total: 2,
            months_done: 1,
            current_month: null,
            games_added: 5,
            games_ignored: 0,
          },
          error: {
            code: 'rate_limited',
            message: 'O Chess.com limitou as requisições. Tente de novo em alguns minutos.',
          },
          last_success_at: null,
        } satisfies SyncStatus)
      }
      if (url === '/api/stats/summary') return jsonResponse(EMPTY_SUMMARY)
      if (url.startsWith('/api/stats/openings')) return jsonResponse({ openings: [] })
      throw new Error(`Unexpected request: ${method} ${url}`)
    })
    vi.stubGlobal('fetch', fetchMock)

    renderApp()

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('A sincronização falhou')
    expect(alert).toHaveTextContent('O Chess.com limitou as requisições.')
    expect(alert).toHaveTextContent('Antes da falha: 5 partidas novas, 0 ignoradas.')
  })

  it('aplica filtros de cor, período e controle de tempo nas consultas e atualiza a tela', async () => {
    const requestedUrls: string[] = []
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      requestedUrls.push(url)
      if (url === '/api/health') return jsonResponse({ status: 'ok', username: 'alice' })
      if (url === '/api/sync') return jsonResponse(IDLE_SYNC)
      if (url === '/api/analysis') return jsonResponse(IDLE_ANALYSIS)
      if (url.startsWith('/api/stats/errors')) return jsonResponse(SAMPLE_ERRORS)
      if (url.startsWith('/api/stats/summary')) return jsonResponse(SAMPLE_SUMMARY)
      if (url.startsWith('/api/stats/openings')) {
        if (url.includes('time_class=daily')) {
          return jsonResponse({ openings: [] })
        }
        if (url.includes('color=white')) {
          return jsonResponse({
            openings: [SAMPLE_OPENINGS.openings[1]],
          })
        }
        return jsonResponse(SAMPLE_OPENINGS)
      }
      throw new Error(`Unexpected request: ${url}`)
    })
    vi.stubGlobal('fetch', fetchMock)

    renderApp()

    expect(await screen.findByText('Italian Game')).toBeInTheDocument()
    expect(getOpeningsTable()).toBeInTheDocument()
    expect(getErrorsTable()).toBeInTheDocument()

    // Filtrar por cor Brancas
    fireEvent.change(screen.getByLabelText('Cor'), { target: { value: 'white' } })
    await waitFor(() => {
      expect(requestedUrls.some((u) => u.includes('/api/stats/openings?color=white'))).toBe(true)
    })
    expect(screen.getByText('com as brancas')).toBeInTheDocument()
    expect(screen.getByText(/As fases e o total consideram as duas cores/)).toBeInTheDocument()
    expect(screen.getByText('2 analisadas com as brancas')).toBeInTheDocument()

    // Filtrar por período 30 dias e controle de tempo Rápida
    fireEvent.change(screen.getByLabelText('Período'), { target: { value: '30' } })
    fireEvent.change(screen.getByLabelText('Controle de tempo'), { target: { value: 'rapid' } })
    await waitFor(() => {
      expect(
        requestedUrls.some(
          (u) =>
            u.includes('/api/stats/summary?') &&
            u.includes('from=') &&
            u.includes('time_class=rapid'),
        ),
      ).toBe(true)
      expect(
        requestedUrls.some(
          (u) =>
            u.includes('/api/stats/errors?') &&
            u.includes('from=') &&
            u.includes('time_class=rapid'),
        ),
      ).toBe(true)
      expect(
        requestedUrls.some(
          (u) =>
            u.includes('/api/stats/openings?') &&
            u.includes('color=white') &&
            u.includes('from=') &&
            u.includes('time_class=rapid'),
        ),
      ).toBe(true)
    })

    // Filtro sem resultados mostra mensagem específica
    fireEvent.change(screen.getByLabelText('Controle de tempo'), { target: { value: 'daily' } })
    expect(await screen.findByText('Nenhuma partida com esses filtros.')).toBeInTheDocument()
  })

  it('navega pelas rotas de placeholders e avisa quando a rota não existe', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url === '/api/health') return jsonResponse({ status: 'ok', username: null })
      throw new Error(`Unexpected request: ${url}`)
    })
    vi.stubGlobal('fetch', fetchMock)

    renderApp('/treino')
    expect(await screen.findByRole('heading', { name: 'Treino' })).toBeInTheDocument()
    expect(screen.getByText('Em breve')).toBeInTheDocument()

    const view = renderApp('/desconhecida')
    expect(await screen.findByRole('heading', { name: 'Página não encontrada' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Ir para o Painel' })).toHaveAttribute('href', '/')
    await waitFor(() => expect(document.title).toBe('Página não encontrada · Treinador'))
    view.unmount()
  })

  it('lida com 409 sync_in_progress ao clicar em sincronizar e erro de stats com retry', async () => {
    let statsFails = true
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      const method = init?.method ?? 'GET'
      if (url === '/api/health') return jsonResponse({ status: 'ok', username: 'alice' })
      if (url === '/api/sync' && method === 'GET') return jsonResponse(IDLE_SYNC)
      if (url === '/api/analysis') return jsonResponse(IDLE_ANALYSIS)
      if (url.startsWith('/api/stats/errors')) return jsonResponse(EMPTY_ERRORS)
      if (url === '/api/sync' && method === 'POST') {
        return jsonResponse(
          { error: { code: 'sync_in_progress', message: 'Já existe uma sincronização em andamento.' } },
          409,
        )
      }
      if (url.startsWith('/api/stats/summary')) {
        if (statsFails) {
          return jsonResponse({ error: { code: 'internal_error', message: 'Falha no banco.' } }, 500)
        }
        return jsonResponse(SAMPLE_SUMMARY)
      }
      if (url.startsWith('/api/stats/openings')) return jsonResponse(SAMPLE_OPENINGS)
      throw new Error(`Unexpected request: ${method} ${url}`)
    })
    vi.stubGlobal('fetch', fetchMock)

    renderApp()

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('Não foi possível carregar as estatísticas')
    expect(alert).toHaveTextContent('Falha no banco.')

    statsFails = false
    fireEvent.click(screen.getByRole('button', { name: 'Tentar de novo' }))
    await waitFor(() => {
      expect(getOpeningsTable()).toBeInTheDocument()
    })

    // 409 sync_in_progress consulta GET /api/sync sem exibir erro
    fireEvent.click(screen.getByRole('button', { name: 'Sincronizar partidas' }))
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith('/api/sync', expect.objectContaining({ method: 'POST' }))
      const syncGets = fetchMock.mock.calls.filter(
        ([u, i]) => u === '/api/sync' && (!i?.method || i.method === 'GET'),
      )
      expect(syncGets.length).toBeGreaterThanOrEqual(2)
    })
    expect(screen.queryByText('Problema na sincronização')).not.toBeInTheDocument()
  })

  it('mostra "—" em abertura mais jogada quando total > 0 e most_played_opening é null', async () => {
    const unknownOnlySummary: Summary = {
      total: 2,
      wins: 1,
      draws: 1,
      losses: 0,
      score: 0.75,
      most_played_opening: null,
      by_color: {
        white: { total: 2, wins: 1, draws: 1, losses: 0, score: 0.75, most_played_opening: null },
        black: { total: 0, wins: 0, draws: 0, losses: 0, score: null, most_played_opening: null },
      },
    }
    const unknownOpenings: Openings = {
      openings: [
        {
          name: 'Desconhecida',
          eco: null,
          color: 'white',
          games: 2,
          wins: 1,
          draws: 1,
          losses: 0,
          score: 0.75,
        },
      ],
    }

    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url === '/api/health') return jsonResponse({ status: 'ok', username: 'alice' })
      if (url === '/api/sync') return jsonResponse(IDLE_SYNC)
      if (url === '/api/analysis') return jsonResponse(IDLE_ANALYSIS)
      if (url.startsWith('/api/stats/errors')) return jsonResponse(EMPTY_ERRORS)
      if (url.startsWith('/api/stats/summary')) return jsonResponse(unknownOnlySummary)
      if (url.startsWith('/api/stats/openings')) return jsonResponse(unknownOpenings)
      throw new Error(`Unexpected request: ${url}`)
    })
    vi.stubGlobal('fetch', fetchMock)

    renderApp()

    expect(await screen.findByText('Desconhecida')).toBeInTheDocument()
    expect(screen.queryByText('Nenhuma partida por aqui ainda')).not.toBeInTheDocument()
    expect(screen.getByText('Abertura mais jogada').parentElement).toHaveTextContent('—')
  })

  it('mostra card de análise: Stockfish ausente, início com parâmetros, polling e tabela de erros por fase', async () => {
    vi.useFakeTimers()

    let engineAvailable = false
    let analysisGetCount = 0
    let errorStats: ErrorStats = EMPTY_ERRORS
    const startedUrls: string[] = []

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      const method = init?.method ?? 'GET'
      if (url === '/api/health') return jsonResponse({ status: 'ok', username: 'alice' })
      if (url === '/api/sync') return jsonResponse(IDLE_SYNC)
      if (url.startsWith('/api/stats/summary')) return jsonResponse(SAMPLE_SUMMARY)
      if (url.startsWith('/api/stats/openings')) return jsonResponse(SAMPLE_OPENINGS)
      if (url.startsWith('/api/stats/errors')) return jsonResponse(errorStats)

      if (url === '/api/analysis' && method === 'GET') {
        analysisGetCount += 1
        if (!engineAvailable) {
          return jsonResponse({
            ...IDLE_ANALYSIS,
            engine: { available: false, version: null, depth: 12 },
            pending_games: 6,
          } satisfies AnalysisStatus)
        }
        if (analysisGetCount <= 2) {
          return jsonResponse({
            ...IDLE_ANALYSIS,
            pending_games: 6,
          } satisfies AnalysisStatus)
        }
        if (analysisGetCount === 3) {
          errorStats = { ...SAMPLE_ERRORS, analyzed_games: 2 }
          return jsonResponse({
            state: 'running',
            started_at: '2026-12-08T14:30:00Z',
            finished_at: null,
            params: { limit: 25, time_class: 'rapid', retry_failed: false },
            progress: { games_total: 4, games_done: 2, games_failed: 0 },
            error: null,
            engine: { available: true, version: 'Stockfish 16', depth: 12 },
            pending_games: 4,
          } satisfies AnalysisStatus)
        }
        errorStats = SAMPLE_ERRORS
        return jsonResponse({
          state: 'completed',
          started_at: '2026-12-08T14:30:00Z',
          finished_at: '2026-12-08T14:30:10Z',
          params: { limit: 25, time_class: 'rapid', retry_failed: false },
          progress: { games_total: 4, games_done: 4, games_failed: 0 },
          error: null,
          engine: { available: true, version: 'Stockfish 16', depth: 12 },
          pending_games: 2,
        } satisfies AnalysisStatus)
      }

      if (url.startsWith('/api/analysis?') && method === 'POST') {
        startedUrls.push(url)
        return jsonResponse(
          {
            state: 'running',
            started_at: '2026-12-08T14:30:00Z',
            finished_at: null,
            params: { limit: 25, time_class: 'rapid', retry_failed: false },
            progress: { games_total: 4, games_done: 0, games_failed: 0 },
            error: null,
            engine: { available: true, version: 'Stockfish 16', depth: 12 },
            pending_games: 6,
          } satisfies AnalysisStatus,
          202,
        )
      }

      throw new Error(`Unexpected request: ${method} ${url}`)
    })
    vi.stubGlobal('fetch', fetchMock)

    renderApp()
    await act(async () => {
      await Promise.resolve()
      await Promise.resolve()
    })

    // Stockfish ausente
    expect(screen.getByText('Stockfish não encontrado')).toBeInTheDocument()
    expect(screen.getByText('6 partidas pendentes de análise.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Analisar partidas' })).toBeDisabled()

    // Recarrega e encontra o Stockfish
    engineAvailable = true
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Verificar o Stockfish de novo' }))
      await Promise.resolve()
    })
    expect(screen.queryByText('Stockfish não encontrado')).not.toBeInTheDocument()
    expect(screen.getByText(/Stockfish 16, profundidade 12\./)).toBeInTheDocument()

    // Validação de limite inválido
    const limitInput = screen.getByLabelText('Máximo de partidas')
    fireEvent.change(limitInput, { target: { value: '0' } })
    expect(screen.getByText('Informe um número de 1 a 10.000.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Analisar partidas' })).toBeDisabled()

    // Preenche limite=25 e controle=rapid e envia
    fireEvent.change(limitInput, { target: { value: '25' } })
    fireEvent.change(screen.getByLabelText('Controle de tempo a analisar'), {
      target: { value: 'rapid' },
    })
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Analisar partidas' }))
      await Promise.resolve()
    })
    expect(startedUrls).toEqual(['/api/analysis?limit=25&time_class=rapid'])
    expect(screen.getByText('Analisando partidas…')).toBeInTheDocument()

    // Primeiro poll (1500ms) -> 2 de 4 analisadas
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1500)
    })
    expect(screen.getByText(/2 de 4 partidas analisadas\./)).toBeInTheDocument()

    // Segundo poll (1500ms) -> completed e tabela de erros por fase atualizada
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1500)
    })
    expect(screen.getByText('Análise concluída: 4 partidas analisadas.')).toBeInTheDocument()

    const errorsTable = getErrorsTable()
    expect(within(errorsTable).getByText('Abertura')).toBeInTheDocument()
    expect(within(errorsTable).getByText('Meio de jogo')).toBeInTheDocument()
    expect(within(errorsTable).getByText('Final')).toBeInTheDocument()
    expect(within(errorsTable).getByText('Total')).toBeInTheDocument()
    expect(screen.getByText('Capivaradas por partida').parentElement).toHaveTextContent('1,5')
    expect(screen.getByText(/Com falha na análise: 1\./)).toBeInTheDocument()
    expect(screen.getByText(/capivarada a partir de 20/)).toBeInTheDocument()
  })

  it('permite parar análise em andamento, exibe falha da análise e erro de stats/errors com retry', async () => {
    let errorsFail = true
    let analysisState: AnalysisStatus = {
      state: 'running',
      started_at: '2026-12-08T14:30:00Z',
      finished_at: null,
      params: { limit: 100, time_class: null, retry_failed: false },
      progress: { games_total: 10, games_done: 3, games_failed: 1 },
      error: null,
      engine: { available: true, version: 'Stockfish 16', depth: 12 },
      pending_games: 7,
    }

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      const method = init?.method ?? 'GET'
      if (url === '/api/health') return jsonResponse({ status: 'ok', username: 'alice' })
      if (url === '/api/sync') return jsonResponse(IDLE_SYNC)
      if (url.startsWith('/api/stats/summary')) return jsonResponse(SAMPLE_SUMMARY)
      if (url.startsWith('/api/stats/openings')) return jsonResponse(SAMPLE_OPENINGS)
      if (url.startsWith('/api/stats/errors')) {
        if (errorsFail) {
          return jsonResponse({ error: { code: 'internal_error', message: 'Erro nos lances.' } }, 500)
        }
        return jsonResponse(SAMPLE_ERRORS)
      }
      if (url === '/api/analysis' && method === 'GET') return jsonResponse(analysisState)
      if (url === '/api/analysis/stop' && method === 'POST') {
        analysisState = {
          ...analysisState,
          state: 'stopped',
          finished_at: '2026-12-08T14:30:04Z',
        }
        return jsonResponse(analysisState)
      }
      throw new Error(`Unexpected request: ${method} ${url}`)
    })
    vi.stubGlobal('fetch', fetchMock)

    renderApp()

    expect(await screen.findByText('Erro nos lances.')).toBeInTheDocument()
    errorsFail = false
    fireEvent.click(screen.getByRole('button', { name: 'Recarregar erros' }))
    await waitFor(() => {
      expect(getErrorsTable()).toBeInTheDocument()
    })

    // Parar análise em andamento
    fireEvent.click(screen.getByRole('button', { name: 'Parar análise' }))
    expect(
      await screen.findByText('Análise parada: 3 partidas analisadas nesta execução. 1 falhou.'),
    ).toBeInTheDocument()
  })
})
