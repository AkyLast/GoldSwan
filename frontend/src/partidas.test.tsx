import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { App } from './App'
import type {
  AnalysisStatus,
  GameDetail,
  GameItem,
  GameMove,
} from './api/types'

// react-chessboard só é um visual: captura as options (boardOrientation) para
// afirmar de quem é a perspectiva do tabuleiro sem depender do DOM gerado.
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

function gameItem(overrides: Partial<GameItem> = {}): GameItem {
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

function gameMove(overrides: Partial<GameMove> = {}): GameMove {
  const ply = overrides.ply ?? 1
  return {
    ply,
    move_number: Math.floor((ply + 1) / 2),
    color: 'white',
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

function gameDetail(overrides: Partial<GameDetail> = {}): GameDetail {
  return {
    game: gameItem(),
    engine: { version: 'Stockfish 16', depth: 12 },
    thresholds: { inaccuracy: 5, mistake: 10, blunder: 20 },
    moves: [],
    ...overrides,
  }
}

function analyzedWhiteDetail(): GameDetail {
  return {
    ...gameDetail(),
    game: gameItem({ id: 1, color: 'white', opponent: 'Bob' }),
    engine: { version: 'Stockfish 16', depth: 12 },
    moves: [
      gameMove({ ply: 1, color: 'white', by_user: true, san: 'e4', uci: 'e2e4', classification: 'inaccuracy' }),
      gameMove({ ply: 2, color: 'black', by_user: false, san: 'c5', uci: 'c7c5', classification: undefined }),
      gameMove({ ply: 3, color: 'white', by_user: true, san: 'Nf3', uci: 'g1f3', classification: 'mistake' }),
      gameMove({ ply: 4, color: 'black', by_user: false, san: 'Nc6', uci: 'b8c6', classification: undefined }),
    ],
  }
}

/**
 * Espera a partida aparecer e os atalhos serem ligados. Eles são ligados num efeito, que pode
 * rodar depois de o texto já estar na tela: uma tecla apertada nesse intervalo se perde.
 */
async function keyboardReady() {
  await screen.findByText('Posição inicial. Avance para ver os lances.')
  await act(async () => {})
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

describe('Partidas (listagem)', () => {
  it('leva filtros para a URL e para a API, acumulando sem perder nenhum', async () => {
    const urls: string[] = []
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      urls.push(url)
      if (url === '/api/health') return jsonResponse({ status: 'ok', username: 'alice' })
      if (url.startsWith('/api/stats/openings')) return jsonResponse({ openings: [] })
      if (url.startsWith('/api/games')) return jsonResponse({ total: 0, limit: 20, offset: 0, games: [] })
      throw new Error(`Unexpected request: ${url}`)
    })
    vi.stubGlobal('fetch', fetchMock)

    renderApp('/partidas')
    await screen.findByText('Nenhuma partida ainda')

    expect(urls.some((u) => u === '/api/games?limit=20&offset=0')).toBe(true)

    fireEvent.change(screen.getByLabelText('Cor'), { target: { value: 'white' } })
    await waitFor(() => {
      expect(urls.some((u) => u.startsWith('/api/games?color=white&limit=20&offset=0'))).toBe(true)
    })

    fireEvent.change(screen.getByLabelText('Resultado'), { target: { value: 'loss' } })
    await waitFor(() => {
      expect(urls.some((u) => u.startsWith('/api/games?color=white&result=loss&limit=20&offset=0'))).toBe(true)
    })

    fireEvent.change(screen.getByLabelText('Controle de tempo'), { target: { value: 'rapid' } })
    await waitFor(() => {
      expect(
        urls.some((u) =>
          u.startsWith('/api/games?color=white&result=loss&time_class=rapid&limit=20&offset=0'),
        ),
      ).toBe(true)
    })

    fireEvent.click(screen.getByRole('button', { name: 'Limpar filtros' }))
    await waitFor(() => {
      expect(urls.some((u) => u === '/api/games?limit=20&offset=0')).toBe(true)
    })
  })

  it('pagina a lista e mantém a página na URL', async () => {
    const games = Array.from({ length: 25 }, (_, i) =>
      gameItem({ id: i + 1, opponent: `Adversário ${i + 1}` }),
    )
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url === '/api/health') return jsonResponse({ status: 'ok', username: 'alice' })
      if (url.startsWith('/api/stats/openings')) return jsonResponse({ openings: [] })
      if (url.startsWith('/api/games')) {
        const offset = Number(new URL(url, 'http://localhost').searchParams.get('offset') ?? '0')
        const page = games.slice(offset, offset + 20)
        return jsonResponse({ total: 25, limit: 20, offset, games: page })
      }
      throw new Error(`Unexpected request: ${url}`)
    })
    vi.stubGlobal('fetch', fetchMock)

    renderApp('/partidas')
    await screen.findByText(/página 1 de 2/)
    expect(screen.getByText(/25 partidas/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Próxima' })).toBeEnabled()
    expect(screen.getByRole('button', { name: 'Anterior' })).toBeDisabled()

    fireEvent.click(screen.getByRole('button', { name: 'Próxima' }))
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining('offset=20'),
        expect.objectContaining({ method: 'GET' }),
      )
    })
    expect(screen.getByRole('button', { name: 'Anterior' })).toBeEnabled()
    expect(screen.getByRole('button', { name: 'Próxima' })).toBeDisabled()
    expect(screen.getByText(/página 2 de 2/)).toBeInTheDocument()
  })

  it('mostra lista vazia sem partidas e com filtros sem resultado', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url === '/api/health') return jsonResponse({ status: 'ok', username: 'alice' })
      if (url.startsWith('/api/stats/openings')) return jsonResponse({ openings: [] })
      if (url.startsWith('/api/games')) return jsonResponse({ total: 0, limit: 20, offset: 0, games: [] })
      throw new Error(`Unexpected request: ${url}`)
    })
    vi.stubGlobal('fetch', fetchMock)

    renderApp('/partidas')
    await screen.findByText('Nenhuma partida ainda')
    expect(screen.queryByText('Nenhuma partida com esses filtros')).not.toBeInTheDocument()

    fireEvent.change(screen.getByLabelText('Cor'), { target: { value: 'white' } })
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining('color=white'),
        expect.objectContaining({ method: 'GET' }),
      )
    })
    await screen.findByText('Nenhuma partida com esses filtros')
  })

  it('exibe erro ao carregar as partidas e permite tentar de novo', async () => {
    let fail = true
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url === '/api/health') return jsonResponse({ status: 'ok', username: 'alice' })
      if (url.startsWith('/api/stats/openings')) return jsonResponse({ openings: [] })
      if (url.startsWith('/api/games')) {
        if (fail) return jsonResponse({ error: { code: 'internal_error', message: 'Falha no banco.' } }, 500)
        return jsonResponse({ total: 0, limit: 20, offset: 0, games: [] })
      }
      throw new Error(`Unexpected request: ${url}`)
    })
    vi.stubGlobal('fetch', fetchMock)

    renderApp('/partidas')
    await screen.findByText('Não foi possível carregar as partidas')
    expect(screen.getByText('Falha no banco.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Tentar de novo' })).toBeInTheDocument()

    fail = false
    fireEvent.click(screen.getByRole('button', { name: 'Tentar de novo' }))
    await waitFor(() => {
      expect(screen.queryByText('Não foi possível carregar as partidas')).not.toBeInTheDocument()
    })
    await screen.findByText('Nenhuma partida ainda')
  })
})

describe('Partida (detalhe)', () => {
  it('vira o tabuleiro para as pretas', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url === '/api/health') return jsonResponse({ status: 'ok', username: 'alice' })
      if (url === '/api/games/1')
        return jsonResponse(
          gameDetail({
            game: gameItem({ color: 'black', opponent: 'Carol', result: 'win' }),
            moves: [
              gameMove({ ply: 1, color: 'white', by_user: false, san: 'e4', uci: 'e2e4' }),
              gameMove({ ply: 2, color: 'black', by_user: true, san: 'c5', uci: 'c7c5' }),
              gameMove({ ply: 3, color: 'white', by_user: false, san: 'Nf3', uci: 'g1f3' }),
              gameMove({ ply: 4, color: 'black', by_user: true, san: 'Nc6', uci: 'b8c6' }),
            ],
          }),
        )
      if (url === '/api/analysis') return jsonResponse(IDLE_ANALYSIS)
      throw new Error(`Unexpected request: ${url}`)
    })
    vi.stubGlobal('fetch', fetchMock)

    renderApp('/partidas/1')
    await screen.findByText(/de pretas/)
    // Com pretas, o tabuleiro é mostrado do ponto de vista das pretas (orientation = black)
    expect(lastBoardOrientation()).toBe('black')
    // O usuário joga as pretas: lance 1 é do adversário, lance 2 é do usuário.
    fireEvent.click(screen.getByRole('button', { name: 'Próximo lance' }))
    expect(screen.getByText('1. e4')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Próximo lance' }))
    expect(screen.getByText('1... c5')).toBeInTheDocument()
  })

  it('vira o tabuleiro para as brancas', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url === '/api/health') return jsonResponse({ status: 'ok', username: 'alice' })
      if (url === '/api/games/1')
        return jsonResponse(
          gameDetail({
            game: gameItem({ color: 'white', opponent: 'Bob', result: 'loss' }),
            moves: [
              gameMove({ ply: 1, color: 'white', by_user: true, san: 'e4', uci: 'e2e4' }),
              gameMove({ ply: 2, color: 'black', by_user: false, san: 'c5', uci: 'c7c5' }),
            ],
          }),
        )
      if (url === '/api/analysis') return jsonResponse(IDLE_ANALYSIS)
      throw new Error(`Unexpected request: ${url}`)
    })
    vi.stubGlobal('fetch', fetchMock)

    renderApp('/partidas/1')
    await screen.findByText(/de brancas/)
    // Com brancas, o tabuleiro é mostrado do ponto de vista das brancas (orientation = white)
    expect(lastBoardOrientation()).toBe('white')
    fireEvent.click(screen.getByRole('button', { name: 'Próximo lance' }))
    expect(screen.getByText('1. e4')).toBeInTheDocument()
  })

  it('navega pelos lances com botões e setas', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url === '/api/health') return jsonResponse({ status: 'ok', username: 'alice' })
      if (url === '/api/games/1') return jsonResponse(analyzedWhiteDetail())
      if (url === '/api/analysis') return jsonResponse(IDLE_ANALYSIS)
      throw new Error(`Unexpected request: ${url}`)
    })
    vi.stubGlobal('fetch', fetchMock)

    renderApp('/partidas/1')
    await keyboardReady()
    expect(screen.getByRole('button', { name: 'Primeiro lance' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Lance anterior' })).toBeDisabled()

    fireEvent.click(screen.getByRole('button', { name: 'Próximo lance' }))
    await waitFor(() => expect(screen.getByText('1. e4')).toBeInTheDocument())

    fireEvent.keyDown(document.documentElement, { key: 'ArrowRight' })
    await waitFor(() => expect(screen.getByText('1... c5')).toBeInTheDocument())

    fireEvent.keyDown(document.documentElement, { key: 'ArrowLeft' })
    await waitFor(() => expect(screen.getByText('1. e4')).toBeInTheDocument())

    fireEvent.click(screen.getByRole('button', { name: 'Primeiro lance' }))
    expect(screen.getByText('Posição inicial. Avance para ver os lances.')).toBeInTheDocument()
  })

  it('pula entre os meus erros com botões e Shift + setas', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url === '/api/health') return jsonResponse({ status: 'ok', username: 'alice' })
      if (url === '/api/games/1') return jsonResponse(analyzedWhiteDetail())
      if (url === '/api/analysis') return jsonResponse(IDLE_ANALYSIS)
      throw new Error(`Unexpected request: ${url}`)
    })
    vi.stubGlobal('fetch', fetchMock)

    renderApp('/partidas/1')
    await keyboardReady()

    expect(screen.getByRole('button', { name: 'Meu erro anterior' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Meu próximo erro' })).toBeEnabled()

    fireEvent.click(screen.getByRole('button', { name: 'Meu próximo erro' }))
    expect(screen.getByText('1. e4')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Meu erro anterior' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Meu próximo erro' })).toBeEnabled()

    fireEvent.keyDown(document.documentElement, { key: 'ArrowRight', shiftKey: true })
    await waitFor(() => expect(screen.getByText('2. Nf3')).toBeInTheDocument())
    expect(screen.getByRole('button', { name: 'Meu erro anterior' })).toBeEnabled()
    expect(screen.getByRole('button', { name: 'Meu próximo erro' })).toBeDisabled()

    fireEvent.keyDown(document.documentElement, { key: 'ArrowLeft', shiftKey: true })
    await waitFor(() => expect(screen.getByText('1. e4')).toBeInTheDocument())
  })

  it('lê o ply da URL e clampa quando está fora do limite', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url === '/api/health') return jsonResponse({ status: 'ok', username: 'alice' })
      if (url === '/api/games/1') return jsonResponse(analyzedWhiteDetail())
      if (url === '/api/analysis') return jsonResponse(IDLE_ANALYSIS)
      throw new Error(`Unexpected request: ${url}`)
    })
    vi.stubGlobal('fetch', fetchMock)

    const view1 = renderApp('/partidas/1?ply=3')
    await screen.findByText('2. Nf3')
    view1.unmount()

    const view2 = renderApp('/partidas/1?ply=9999')
    await screen.findByText('2... Nc6')
    expect(screen.getByRole('button', { name: 'Último lance' })).toBeDisabled()
    view2.unmount()
  })

  it('mostra partida sem análise sem gráfico nem engine', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url === '/api/health') return jsonResponse({ status: 'ok', username: 'alice' })
      if (url === '/api/games/1')
        return jsonResponse(gameDetail({ game: gameItem({ analysis_status: 'pending' }), engine: null, moves: [] }))
      if (url === '/api/analysis') return jsonResponse(IDLE_ANALYSIS)
      throw new Error(`Unexpected request: ${url}`)
    })
    vi.stubGlobal('fetch', fetchMock)

    renderApp('/partidas/1')
    await act(async () => { await Promise.resolve() })
    await screen.findByText('Partida ainda não analisada')
    expect(screen.queryByText(/Analisada com/)).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Analisar esta partida' })).toBeInTheDocument()
  })

  it('pede a análise da partida e faz polling até ficar pronta', async () => {
    vi.useFakeTimers()
    let gameCall = 0
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      const method = init?.method ?? 'GET'
      if (url === '/api/health') return jsonResponse({ status: 'ok', username: 'alice' })
      if (url === '/api/games/1') {
        gameCall += 1
        if (gameCall === 1)
          return jsonResponse(gameDetail({ game: gameItem({ analysis_status: 'pending' }), engine: null, moves: [] }))
        return jsonResponse(analyzedWhiteDetail())
      }
      if (url === '/api/games/1/analysis' && method === 'POST') {
        return jsonResponse({ game_id: 1, analysis_status: 'queued', analysis: IDLE_ANALYSIS })
      }
      if (url === '/api/analysis') return jsonResponse(IDLE_ANALYSIS)
      throw new Error(`Unexpected request: ${method} ${url}`)
    })
    vi.stubGlobal('fetch', fetchMock)

    renderApp('/partidas/1')
    await act(async () => { await Promise.resolve() })
    expect(screen.getByText('Partida ainda não analisada')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Analisar esta partida' })).toBeInTheDocument()

    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Analisar esta partida' }))
      await Promise.resolve()
    })
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/games/1/analysis',
      expect.objectContaining({ method: 'POST' }),
    )
    expect(screen.getByText('Na fila de análise…')).toBeInTheDocument()

    await act(async () => {
      await vi.advanceTimersByTimeAsync(1500)
    })
    expect(screen.getByText(/Analisada com Stockfish 16, profundidade 12\./)).toBeInTheDocument()
    expect(gameCall).toBe(2)
    vi.useRealTimers()
  })

  it('pula a partida para a frente da fila quando ela já está enfileirada', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      const method = init?.method ?? 'GET'
      if (url === '/api/health') return jsonResponse({ status: 'ok', username: 'alice' })
      if (url === '/api/games/1')
        return jsonResponse(gameDetail({ game: gameItem({ analysis_status: 'queued' }), engine: null, moves: [] }))
      if (url === '/api/games/1/analysis' && method === 'POST') {
        return jsonResponse({ game_id: 1, analysis_status: 'queued', analysis: IDLE_ANALYSIS })
      }
      if (url === '/api/analysis') return jsonResponse(IDLE_ANALYSIS)
      throw new Error(`Unexpected request: ${method} ${url}`)
    })
    vi.stubGlobal('fetch', fetchMock)

    renderApp('/partidas/1')
    await screen.findByText('Na fila de análise…')
    expect(screen.getByRole('button', { name: 'Analisar esta partida agora' })).toBeInTheDocument()

    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Analisar esta partida agora' }))
      await Promise.resolve()
    })
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        '/api/games/1/analysis',
        expect.objectContaining({ method: 'POST' }),
      )
    })
    expect(screen.getByText('Ela é a próxima da fila.')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Analisar esta partida agora' })).not.toBeInTheDocument()
  })

  it('mostra partida não encontrada para id inválido (422) e inexistente (404), sem tentar de novo', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url === '/api/health') return jsonResponse({ status: 'ok', username: 'alice' })
      if (url === '/api/games/abc')
        return jsonResponse({ error: { code: 'invalid_parameter', message: 'Parâmetro inválido: id.' } }, 422)
      if (url === '/api/games/999')
        return jsonResponse({ error: { code: 'game_not_found', message: 'Partida não encontrada.' } }, 404)
      throw new Error(`Unexpected request: ${url}`)
    })
    vi.stubGlobal('fetch', fetchMock)

    const view1 = renderApp('/partidas/abc')
    await screen.findByText('Partida não encontrada')
    expect(screen.queryByRole('button', { name: 'Tentar de novo' })).not.toBeInTheDocument()
    view1.unmount()

    const view2 = renderApp('/partidas/999')
    await screen.findByText('Partida não encontrada')
    expect(screen.queryByRole('button', { name: 'Tentar de novo' })).not.toBeInTheDocument()
    view2.unmount()
  })

  it('não captura atalhos do teclado com foco num link fora do tabuleiro', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url === '/api/health') return jsonResponse({ status: 'ok', username: 'alice' })
      if (url === '/api/games/1') return jsonResponse(analyzedWhiteDetail())
      if (url === '/api/analysis') return jsonResponse(IDLE_ANALYSIS)
      throw new Error(`Unexpected request: ${url}`)
    })
    vi.stubGlobal('fetch', fetchMock)

    renderApp('/partidas/1')
    await keyboardReady()

    const link = screen.getByRole('link', { name: /Ver no Chess.com/ })
    link.focus()
    fireEvent.keyDown(link, { key: 'ArrowRight' })
    expect(screen.getByText('Posição inicial. Avance para ver os lances.')).toBeInTheDocument()
    expect(screen.queryByText('1. e4')).not.toBeInTheDocument()

    fireEvent.keyDown(document.documentElement, { key: 'ArrowRight' })
    await waitFor(() => expect(screen.getByText('1. e4')).toBeInTheDocument())
  })
})
