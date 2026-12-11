import { readFileSync } from 'node:fs'
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter, useLocation, useNavigate } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { Chessboard } from 'react-chessboard'
import { App } from './App'
import { MiniBoard } from './components/openings/MiniBoard'
import { repertoireMarksOnLine } from './openingParams'
import type {
  IndexStatus,
  Position,
  PositionGame,
  TreeMove,
} from './api/types'

vi.mock('react-chessboard', async (importOriginal) => {
  const calls: any[] = []
  function ChessboardMock(props: any) {
    calls.push(props.options)
    return null
  }
  ;(ChessboardMock as any).calls = calls
  return { ...(await importOriginal<typeof import('react-chessboard')>()), Chessboard: ChessboardMock }
})

const board = () => ((Chessboard as any).calls as any[]).at(-1)

const placed = (svg: Element) =>
  [...svg.querySelectorAll('use')].map((use) => `${use.getAttribute('data-piece')}@${use.getAttribute('x')},${use.getAttribute('y')}`)

const IDLE: IndexStatus = { state: 'idle', total_games: 10, pending_games: 0 }

const json = (data: unknown, status = 200) =>
  new Response(JSON.stringify(data), { status, headers: { 'Content-Type': 'application/json' } })

function treeMove(overrides: Partial<TreeMove>): TreeMove {
  return {
    uci: 'e2e4',
    san: 'e4',
    games: 4,
    wins: 2,
    draws: 1,
    losses: 1,
    score: 0.625,
    avg_win_chance: 51.8,
    analyzed_games: 3,
    in_theory: true,
    in_repertoire: false,
    opening: { eco: 'B00', name: "King's Pawn Game", family: "King's Pawn Game" },
    ...overrides,
  }
}

function position(overrides: Partial<Position> = {}): Position {
  return {
    color: 'white',
    line: [],
    fen: 'start',
    user_to_move: true,
    in_theory: true,
    opening: null,
    stats: { games: 5, wins: 3, draws: 1, losses: 1, score: 0.7, ended_here: 1 },
    repertoire_move: null,
    moves: [
      treeMove({}),
      treeMove({
        uci: 'a2a3',
        san: 'a3',
        in_theory: false,
        avg_win_chance: null,
        analyzed_games: 0,
      }),
      treeMove({
        uci: 'd2d4',
        san: 'd4',
        games: 0,
        wins: 0,
        draws: 0,
        losses: 0,
        score: null,
        avg_win_chance: null,
        analyzed_games: 0,
      }),
    ],
    theory_exits: { by_user: 0, by_opponent: 0, none: 0, top: [] },
    index: IDLE,
    ...overrides,
  }
}

const NO_GAMES = { total: 0, limit: 20, offset: 0, games: [], index: IDLE }

interface Call {
  method: string
  path: string
  params: URLSearchParams
  body: any
}

type Handler = (call: Call) => unknown

/** Simula a API; `handler` pode devolver undefined para cair na resposta padrão. */
function stubApi(handler: Handler = () => undefined) {
  const calls: Call[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = new URL(String(input), 'http://localhost')
      const call: Call = {
        method: init?.method ?? 'GET',
        path: url.pathname,
        params: url.searchParams,
        body: init?.body ? JSON.parse(String(init.body)) : undefined,
      }
      calls.push(call)
      const custom = await handler(call)
      if (custom instanceof Response) return custom
      if (custom !== undefined) return json(custom)
      if (call.path === '/api/health') return json({ status: 'ok', username: 'alice' })
      if (call.path === '/api/openings/index') return json({ index: IDLE })
      if (call.path === '/api/openings/position') return json(position())
      if (call.path === '/api/openings/position/games') return json(NO_GAMES)
      throw new Error(`Unexpected request: ${input}`)
    }),
  )
  return calls
}

let location = ''
let navigate: ReturnType<typeof useNavigate>

function Probe() {
  const current = useLocation()
  navigate = useNavigate()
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

const lineOf = (calls: Call[], path = '/api/openings/position') =>
  calls.filter((c) => c.path === path).map((c) => c.params.get('line') ?? '')

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('Aberturas: ranking', () => {
  it('abre a árvore na linha da família, mantendo cor e filtros', async () => {
    const calls = stubApi((call) =>
      call.path === '/api/openings/ranking'
        ? {
            color: 'black',
            index: IDLE,
            openings: [
              {
                family: "Queen's Pawn Game",
                eco: 'D00',
                games: 8,
                wins: 4,
                draws: 0,
                losses: 4,
                score: 0.5,
                line: [
                  { uci: 'd2d4', san: 'd4' },
                  { uci: 'd7d5', san: 'd5' },
                ],
              },
            ],
          }
        : undefined,
    )
    renderApp('/aberturas?color=black&time_class=rapid')

    fireEvent.click(await screen.findByRole('link', { name: "Queen's Pawn Game" }))
    await screen.findByRole('heading', { name: 'Lances jogados' })

    expect(location).toBe('/aberturas?color=black&line=d2d4%2Cd7d5&time_class=rapid')
    const ranking = calls.find((c) => c.path === '/api/openings/ranking')!
    expect(ranking.params.get('color')).toBe('black')
    expect(ranking.params.get('time_class')).toBe('rapid')
    expect(lineOf(calls)).toContain('d2d4,d7d5')
    expect(board().boardOrientation).toBe('black')
  })
})

describe('Aberturas: cartões do ranking', () => {
  const opening = (family: string, line: { uci: string; san: string }[], extra = {}) => ({
    family, eco: 'D00', games: 84, wins: 45, draws: 6, losses: 33, score: 0.5714, line, ...extra,
  })
  const D4 = [{ uci: 'd2d4', san: 'd4' }, { uci: 'd7d5', san: 'd5' }]
  const E4 = [{ uci: 'e2e4', san: 'e4' }, { uci: 'e7e5', san: 'e5' }]
  const entry = (line: { uci: string; san: string }[], move: { uci: string; san: string }, followed: number, deviated: number) => ({
    line, fen: 'x', move, opening: null, followed, deviated, updated_at: '2026-12-08T14:30:00Z',
  })
  const ranking = (repertoire?: unknown) => stubApi((call) => {
    if (call.path === '/api/openings/ranking') return { color: 'white', index: IDLE, openings: [opening("Queen's Pawn Game", D4), opening("King's Pawn Game", E4, { eco: 'C20' })] }
    if (call.path === '/api/repertoire') return repertoire === undefined ? new Response('{}', { status: 500 }) : repertoire
    return undefined
  })

  it('cada família é um cartão com miniatura da linha principal, partidas, V/E/D e aproveitamento', async () => {
    ranking({ color: 'white', index: IDLE, entries: [] })
    renderApp('/aberturas?color=white')
    const list = await screen.findByRole('list', { name: 'Ranking de aberturas' })
    const cards = within(list).getAllByRole('listitem')
    expect(cards).toHaveLength(2)
    expect(within(cards[0]).getByRole('link', { name: "Queen's Pawn Game" })).toBeInTheDocument()
    expect(within(cards[0]).getByText('D00 · 1. d4 d5')).toBeInTheDocument()
    expect(within(cards[0]).getByText('84 partidas')).toBeInTheDocument()
    expect(within(cards[0]).getByText('45 vitórias, 6 empates, 33 derrotas')).toBeInTheDocument()
    expect(within(cards[0]).getByText('57%')).toBeInTheDocument()
    const mini = within(cards[0]).getByRole('img', { name: /^Posição da linha principal de Queen's Pawn Game\. / })
    expect(mini.tagName.toLowerCase()).toBe('svg')
    expect(mini.getAttribute('aria-label')).toContain('Brancas: rei e1')
    expect(placed(mini)).toHaveLength(32)
    expect(placed(mini)).toContain('wP@3,4')
    expect(placed(mini)).toContain('bP@3,3')
    expect(placed(mini)).not.toContain('wP@3,6')
    expect(placed(mini)).not.toContain('bP@3,1')
    expect(mini.querySelectorAll('button, [tabindex], input')).toHaveLength(0)
    expect(cards[0].querySelector('.board, [data-column]')).toBeNull()
  })

  it('as miniaturas reaproveitam as doze peças de um único sprite', async () => {
    ranking({ color: 'white', index: IDLE, entries: [] })
    renderApp('/aberturas?color=white')
    await screen.findByRole('list', { name: 'Ranking de aberturas' })
    expect(document.querySelectorAll('symbol[id^="mini-piece-"]')).toHaveLength(12)
    expect(document.querySelector('.mini-sprite')).toHaveAttribute('aria-hidden', 'true')
    const ids = [...document.querySelectorAll('.mini-board use')].map((use) => use.getAttribute('href')!.slice(1))
    expect(ids.length).toBeGreaterThan(0)
    for (const id of ids) expect(document.getElementById(id)?.tagName.toLowerCase()).toBe('symbol')
  })

  it('o tabuleiro da miniatura tem 32 casas escuras e a casa de baixo à esquerda escura', () => {
    const { container } = render(<MiniBoard fen="8/8/8/8/8/8/8/8 w - - 0 1" orientation="white" label="vazio" />)
    const dark = container.querySelector('path')!.getAttribute('d')!
    expect(dark.match(/z/g)).toHaveLength(32)
    expect(dark).toContain('M0 7h1v1h-1z')
    expect(dark).not.toContain('M0 0h1v1h-1z')
  })

  it('a miniatura fica do lado de quem joga', async () => {
    stubApi((call) =>
      call.path === '/api/openings/ranking'
        ? { color: 'black', index: IDLE, openings: [opening('Sicilian Defense', [{ uci: 'e2e4', san: 'e4' }, { uci: 'c7c5', san: 'c5' }])] }
        : call.path === '/api/repertoire' ? { color: 'black', index: IDLE, entries: [] } : undefined,
    )
    renderApp('/aberturas?color=black')
    await screen.findByRole('list', { name: 'Ranking de aberturas' })
    const mini = await screen.findByRole('img', { name: /^Posição da linha principal de Sicilian Defense\. / })
    expect(placed(mini)).toContain('wP@3,3')
    expect(placed(mini)).toContain('bP@5,4')
    expect(placed(mini)).toContain('wK@3,0')
    expect(placed(mini)).toContain('bK@3,7')
  })

  it('o cartão diz quantos lances marcados há na linha, sem razão nem porcentagem de partidas', async () => {
    ranking({
      color: 'white', index: IDLE,
      entries: [
        entry([], { uci: 'd2d4', san: 'd4' }, 60, 20),
        entry(D4, { uci: 'c1f4', san: 'Bf4' }, 24, 15),
        entry([], { uci: 'e2e4', san: 'e4' }, 5, 5),
        entry([{ uci: 'g1f3', san: 'Nf3' }], { uci: 'd7d5', san: 'd5' }, 99, 99),
      ],
    })
    renderApp('/aberturas?color=white')
    const cards = within(await screen.findByRole('list', { name: 'Ranking de aberturas' })).getAllByRole('listitem')
    await waitFor(() => expect(within(cards[0]).getByText('2 lances marcados nesta linha ou a partir dela')).toBeInTheDocument())
    expect(within(cards[1]).getByText('1 lance marcado nesta linha ou a partir dela')).toBeInTheDocument()
    for (const card of cards) {
      expect(card.textContent).not.toMatch(/Repertório seguido|decisões|119|71%/)
      expect(card.querySelectorAll('.score-value')).toHaveLength(1)
    }
  })

  it('marcas encadeadas e mais fundas que a linha são contadas uma vez cada, sem somar as partidas', async () => {
    const LONDON = [{ uci: 'd2d4', san: 'd4' }, { uci: 'd7d5', san: 'd5' }, { uci: 'c1f4', san: 'Bf4' }]
    stubApi((call) => {
      if (call.path === '/api/openings/ranking') return { color: 'white', index: IDLE, openings: [opening('London System', LONDON, { games: 40 })] }
      if (call.path === '/api/repertoire') {
        return {
          color: 'white', index: IDLE,
          entries: [
            entry([], { uci: 'd2d4', san: 'd4' }, 300, 100),
            entry([LONDON[0]], { uci: 'd7d5', san: 'd5' }, 250, 50),
            entry(LONDON.slice(0, 2), { uci: 'c1f4', san: 'Bf4' }, 200, 40),
            entry([...LONDON, { uci: 'e7e6', san: 'e6' }, { uci: 'e2e3', san: 'e3' }, { uci: 'c7c6', san: 'c6' }, { uci: 'b1d2', san: 'Nbd2' }, { uci: 'g8f6', san: 'Nf6' }], { uci: 'c2c3', san: 'c3' }, 20, 10),
          ],
        }
      }
      return undefined
    })
    renderApp('/aberturas?color=white')
    const card = within(await screen.findByRole('list', { name: 'Ranking de aberturas' })).getAllByRole('listitem')[0]
    expect(await within(card).findByText('4 lances marcados nesta linha ou a partir dela')).toBeInTheDocument()
    expect(card.textContent).not.toMatch(/400|290|240|%.*%/)
    expect(card.textContent).not.toContain('de 40 partidas')
  })

  it('sem marcas dessa abertura, ou sem repertório, o cartão não fala de repertório', async () => {
    ranking({ color: 'white', index: IDLE, entries: [entry([], { uci: 'c2c4', san: 'c4' }, 3, 3)] })
    renderApp('/aberturas?color=white')
    const cards = within(await screen.findByRole('list', { name: 'Ranking de aberturas' })).getAllByRole('listitem')
    await act(async () => {})
    for (const card of cards) expect(within(card).queryByText(/marcado|repertório/i)).toBeNull()
  })

  it('se o repertório não carrega, os cartões aparecem como antes, sem aviso', async () => {
    ranking()
    renderApp('/aberturas?color=white')
    const cards = within(await screen.findByRole('list', { name: 'Ranking de aberturas' })).getAllByRole('listitem')
    await act(async () => {})
    expect(within(cards[0]).queryByText(/Repertório|repertório/)).toBeNull()
    expect(screen.queryByRole('alert')).toBeNull()
    expect(within(cards[0]).getByRole('link', { name: "Queen's Pawn Game" })).toBeInTheDocument()
  })

  it('repertoireMarksOnLine conta as marcas cujo caminho é prefixo da linha ou continua depois dela', () => {
    const marks = [
      entry([], { uci: 'd2d4', san: 'd4' }, 1, 2),
      entry(D4, { uci: 'c1f4', san: 'Bf4' }, 3, 4),
      entry([{ uci: 'd2d4', san: 'd4' }, { uci: 'd7d5', san: 'd5' }, { uci: 'c1f4', san: 'Bf4' }], { uci: 'g8f6', san: 'Nf6' }, 5, 6),
      entry([], { uci: 'e2e4', san: 'e4' }, 100, 100),
    ] as never
    expect(repertoireMarksOnLine(['d2d4', 'd7d5'], marks)).toBe(3)
    expect(repertoireMarksOnLine(['d2d4', 'd7d5', 'c1f4'], marks)).toBe(3)
    expect(repertoireMarksOnLine(['d2d4', 'd7d5', 'c1f4', 'g8f6'], marks)).toBe(3)
    expect(repertoireMarksOnLine(['d2d4'], marks)).toBe(3)
    expect(repertoireMarksOnLine(['e2e4'], marks)).toBe(1)
    expect(repertoireMarksOnLine(['c2c4'], marks)).toBe(0)
    expect(repertoireMarksOnLine([], marks)).toBe(0)
    expect(repertoireMarksOnLine(['d2d4', 'c7c5'], marks)).toBe(1)
  })
})

describe('Aberturas: árvore', () => {
  it('mostra base, chance média e teoria não jogada; avança e Voltar funciona', async () => {
    const calls = stubApi()
    renderApp('/aberturas?color=white&line=')

    const played = await screen.findByRole('table', { name: 'Lances jogados' })
    expect(within(played).getByText('Fora da base')).toBeInTheDocument()
    expect(within(played).getByText(/51,8% \(3 partidas analisadas\)/)).toBeInTheDocument()
    expect(within(played).getByText(/nenhuma partida analisada/)).toBeInTheDocument()
    const unplayed = screen.getByRole('list', { name: 'Continuações sem partidas' })
    expect(within(unplayed).getByRole('button', { name: '1. d4' })).toBeInTheDocument()

    fireEvent.click(within(played).getByRole('button', { name: '1. e4' }))
    expect(location).toBe('/aberturas?color=white&line=e2e4')
    await waitFor(() => expect(lineOf(calls)).toContain('e2e4'))
    expect(board().position).toContain('4P3')

    act(() => void navigate(-1))
    expect(location).toBe('/aberturas?color=white&line=')
    expect(board().position).not.toContain('4P3')
  })

  it('aceita lance jogado no tabuleiro e ignora lance ilegal', async () => {
    stubApi()
    renderApp('/aberturas?color=white&line=')
    await screen.findByRole('table', { name: 'Lances jogados' })

    act(() => {
      expect(board().onPieceDrop({ sourceSquare: 'e2', targetSquare: 'e5' })).toBe(false)
    })
    expect(location).toBe('/aberturas?color=white&line=')

    act(() => {
      expect(board().onPieceDrop({ sourceSquare: 'g1', targetSquare: 'f3' })).toBe(true)
    })
    expect(location).toBe('/aberturas?color=white&line=g1f3')

    // Clique na origem e depois no destino.
    act(() => board().onSquareClick({ square: 'd7' }))
    act(() => board().onSquareClick({ square: 'd5' }))
    expect(location).toBe('/aberturas?color=white&line=g1f3%2Cd7d5')
  })

  it('mostra o tabuleiro com a orientação de quem joga de pretas', async () => {
    stubApi()
    renderApp('/aberturas?color=black&line=')
    await screen.findByRole('table', { name: 'Lances jogados' })
    expect(board().boardOrientation).toBe('black')
  })

  it('não deixa a resposta atrasada de outra posição aparecer', async () => {
    let release!: (value: Position) => void
    stubApi((call) => {
      if (call.path !== '/api/openings/position') return undefined
      if (call.params.get('line') === 'e2e4') {
        return new Promise<Position>((resolve) => (release = resolve))
      }
      if (call.params.get('line') === 'e2e4,e7e5') {
        return position({ opening: { eco: 'C20', name: 'Atual', family: 'Atual' } })
      }
      return undefined
    })
    renderApp('/aberturas?color=white&line=')
    const played = await screen.findByRole('table', { name: 'Lances jogados' })

    fireEvent.click(within(played).getByRole('button', { name: '1. e4' }))
    // A lista da posição anterior não fica na tela enquanto a nova carrega.
    expect(screen.queryByRole('table', { name: 'Lances jogados' })).not.toBeInTheDocument()
    await waitFor(() => expect(release).toBeDefined())

    act(() => void navigate('/aberturas?color=white&line=e2e4,e7e5'))
    expect(await screen.findByRole('heading', { name: 'Atual' })).toBeInTheDocument()

    await act(async () => {
      release(position({ opening: { eco: 'B00', name: 'Atrasada', family: 'Atrasada' } }))
    })
    expect(screen.getByRole('heading', { name: 'Atual' })).toBeInTheDocument()
    expect(screen.queryByText('Atrasada')).not.toBeInTheDocument()
  })

  it('recusa linha ilegal sem chamar a API', async () => {
    const calls = stubApi()
    renderApp('/aberturas?color=white&line=e2e5')
    expect(await screen.findByText('Linha inválida')).toBeInTheDocument()
    expect(lineOf(calls)).toHaveLength(0)
  })

  it('mostra o erro e tenta de novo', async () => {
    let fail = true
    stubApi((call) =>
      call.path === '/api/openings/position' && fail
        ? json({ error: { code: 'internal_error', message: 'Falhou aqui.' } }, 500)
        : undefined,
    )
    renderApp('/aberturas?color=white&line=')
    expect(await screen.findByText('Falhou aqui.')).toBeInTheDocument()
    fail = false
    fireEvent.click(screen.getByRole('button', { name: 'Tentar de novo' }))
    expect(await screen.findByRole('table', { name: 'Lances jogados' })).toBeInTheDocument()
  })

  it('liga as partidas e os exemplos ao lance certo, inclusive sem lance seguinte', async () => {
    const game: PositionGame = {
      id: 7,
      end_time: '2026-12-02T20:15:00Z',
      opponent: 'seguiu',
      opponent_rating: 1265,
      result: 'loss',
      time_class: 'rapid',
      opening_name: "Queen's Pawn Game",
      ply: 3,
      move: { uci: 'a2a3', san: 'a3' },
      theory_exit: { ply: 3, move_number: 2, by_user: true, uci: 'a2a3', san: 'a3' },
    }
    const calls = stubApi((call) => {
      if (call.path === '/api/openings/position/games') {
        return {
          ...NO_GAMES,
          total: 2,
          games: [game, { ...game, id: 8, opponent: 'parou', move: null, theory_exit: null }],
        }
      }
      if (call.path === '/api/openings/position') {
        return position({
          theory_exits: {
            by_user: 1,
            by_opponent: 0,
            none: 1,
            top: [
              {
                ply: 3,
                move_number: 2,
                by_user: true,
                uci: 'a2a3',
                san: 'a3',
                line: [
                  { uci: 'd2d4', san: 'd4' },
                  { uci: 'd7d5', san: 'd5' },
                ],
                games: 1,
                score: 0,
                example: { game_id: 7, ply: 3 },
              },
            ],
          },
        })
      }
      return undefined
    })
    renderApp('/aberturas?color=white&line=d2d4,d7d5')

    const list = await screen.findByRole('list', { name: 'Partidas desta posição' })
    expect(within(list).getByRole('link', { name: /seguiu/ })).toHaveAttribute(
      'href',
      '/partidas/7?ply=3',
    )
    expect(within(list).getByRole('link', { name: /parou/ })).toHaveAttribute(
      'href',
      '/partidas/8?ply=2',
    )
    expect(screen.getByRole('link', { name: /Ver exemplo/ })).toHaveAttribute(
      'href',
      '/partidas/7?ply=3',
    )

    fireEvent.change(screen.getByLabelText('Lance seguinte'), { target: { value: 'a2a3' } })
    expect(location).toContain('move=a2a3')
    await waitFor(() =>
      expect(
        calls.some(
          (c) => c.path === '/api/openings/position/games' && c.params.get('move') === 'a2a3',
        ),
      ).toBe(true),
    )
  })
})

describe('Aberturas: saídas da teoria', () => {
  const exit = (line: [string, string][], ply: number, game: number) => ({
    ply,
    move_number: Math.ceil(ply / 2),
    by_user: true,
    uci: 'h2h3',
    san: 'h3',
    line: line.map(([uci, san]) => ({ uci, san })),
    games: 1,
    score: 0.5,
    example: { game_id: game, ply },
  })

  it('distingue o mesmo lance saindo de posições diferentes, sem chave repetida', async () => {
    const errors = vi.spyOn(console, 'error')
    const top = [
      exit(
        [
          ['e2e4', 'e4'],
          ['e7e5', 'e5'],
        ],
        3,
        1,
      ),
      exit(
        [
          ['d2d4', 'd4'],
          ['d7d5', 'd5'],
        ],
        3,
        2,
      ),
      exit(
        [
          ['c2c4', 'c4'],
          ['c7c5', 'c5'],
        ],
        3,
        3,
      ),
      exit([], 1, 4),
    ]
    stubApi((call) =>
      call.path === '/api/openings/position'
        ? position({ theory_exits: { by_user: 4, by_opponent: 0, none: 0, top } })
        : undefined,
    )
    renderApp('/aberturas?color=white&line=')

    const list = await screen.findByRole('list', { name: 'Lances de saída mais comuns' })
    const rows = within(list).getAllByRole('listitem')
    expect(rows.map((row) => row.firstElementChild!.textContent)).toEqual([
      'Depois de 1. e4 e5: 2. h3',
      'Depois de 1. d4 d5: 2. h3',
      'Depois de 1. c4 c5: 2. h3',
      'Na posição inicial: 1. h3',
    ])
    expect(
      within(list).getByRole('link', { name: /depois de 1\. d4 d5/ }),
    ).toHaveAttribute('href', '/partidas/2?ply=3')
    expect(errors.mock.calls.flat().join(' ')).not.toMatch(/same key/)
  })
})

describe('Aberturas: saídas da teoria sem contagem', () => {
  const NONE = 'Nenhuma partida passou por aqui.'
  const UNKNOWN = 'Não foi possível determinar a saída da base nestas partidas.'

  it.each([
    [0, NONE, UNKNOWN],
    [4, UNKNOWN, NONE],
  ])('com %i partidas na posição diz a coisa certa', async (games, shown, hidden) => {
    stubApi((call) =>
      call.path === '/api/openings/position'
        ? position({ stats: { ...position().stats, games } })
        : undefined,
    )
    renderApp('/aberturas?color=white&line=')

    expect(await screen.findByText(shown)).toBeInTheDocument()
    expect(screen.queryByText(hidden)).not.toBeInTheDocument()
  })
})

describe('Período com as datas trocadas', () => {
  const dates = 'from=2026-06-01&to=2026-01-01'

  it.each([
    ['ranking', `color=white&${dates}`],
    ['árvore', `color=white&line=&${dates}`],
    ['desvios', `color=white&view=deviations&${dates}`],
  ])('explica em português e não chama a API (%s)', async (_, query) => {
    const calls = stubApi()
    renderApp(`/aberturas?${query}`)

    expect(await screen.findByText('Período inválido')).toBeInTheDocument()
    expect(screen.getByText(/A data em “De” é depois da data em “Até”/)).toBeInTheDocument()
    expect(calls.filter((c) => c.params.has('from') || c.params.has('to'))).toEqual([])
  })

  it('volta a buscar quando as datas são corrigidas', async () => {
    const calls = stubApi()
    renderApp(`/aberturas?color=white&line=&${dates}`)
    await screen.findByText('Período inválido')

    fireEvent.change(screen.getByLabelText('Até'), { target: { value: '2026-12-01' } })
    expect(await screen.findByRole('table', { name: 'Lances jogados' })).toBeInTheDocument()
    expect(screen.queryByText('Período inválido')).not.toBeInTheDocument()
    const sent = calls.find((c) => c.path === '/api/openings/position')!
    expect([sent.params.get('from'), sent.params.get('to')]).toEqual(['2026-06-01', '2026-12-01'])
  })

  it('vale também para a lista de partidas; o mesmo dia é um período válido', async () => {
    const calls = stubApi((call) => {
      if (call.path === '/api/games') return { total: 0, limit: 20, offset: 0, games: [] }
      if (call.path === '/api/stats/openings') return { openings: [] }
      return undefined
    })
    const games = () => calls.filter((c) => c.path === '/api/games')
    renderApp(`/partidas?${dates}`)

    expect(await screen.findByText('Período inválido')).toBeInTheDocument()
    expect(games()).toEqual([])

    fireEvent.change(screen.getByLabelText('Até'), { target: { value: '2026-06-01' } })
    expect(await screen.findByText('Nenhuma partida com esses filtros')).toBeInTheDocument()
    expect(games()).toHaveLength(1)
  })
})

describe('Aberturas: repertório', () => {
  it('marca, troca e remove, relendo a posição', async () => {
    let mark: { uci: string; san: string } | null = null
    const calls = stubApi((call) => {
      if (call.path === '/api/repertoire' && call.method === 'PUT') {
        mark = { uci: call.body.move, san: call.body.move === 'e2e4' ? 'e4' : 'a3' }
        return { color: 'white', line: [], fen: '', move: mark, updated_at: '' }
      }
      if (call.path === '/api/repertoire' && call.method === 'DELETE') {
        mark = null
        return { removed: true }
      }
      if (call.path === '/api/openings/position') {
        const base = position()
        return {
          ...base,
          repertoire_move: mark,
          moves: base.moves.map((m) => ({ ...m, in_repertoire: m.uci === mark?.uci })),
        }
      }
      return undefined
    })
    renderApp('/aberturas?color=white&line=')

    fireEvent.click(await screen.findByRole('button', { name: 'Marcar no repertório: 1. e4' }))
    expect(await screen.findByText('Lance salvo no repertório: e4.')).toBeInTheDocument()
    expect(await screen.findByText('No repertório')).toBeInTheDocument()
    expect(calls.find((c) => c.method === 'PUT')!.body).toEqual({
      color: 'white',
      line: [],
      move: 'e2e4',
    })

    fireEvent.click(screen.getByRole('button', { name: 'Marcar no repertório: 1. a3' }))
    expect(await screen.findByText('Lance salvo no repertório: a3.')).toBeInTheDocument()

    fireEvent.click(await screen.findByRole('button', { name: 'Remover do repertório' }))
    expect(await screen.findByText('Nenhum lance marcado nesta posição.')).toBeInTheDocument()
    const removal = calls.find((c) => c.method === 'DELETE')!
    expect(removal.params.get('color')).toBe('white')
    expect(removal.params.get('line')).toBe('')
  })

  it('não oferece marcar na vez do adversário', async () => {
    stubApi((call) =>
      call.path === '/api/openings/position' ? position({ user_to_move: false }) : undefined,
    )
    renderApp('/aberturas?color=black&line=')
    await screen.findByRole('table', { name: 'Lances jogados' })
    expect(screen.queryByRole('button', { name: /repertório/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'Seu repertório' })).not.toBeInTheDocument()
  })

  it('lista os desvios com link para a partida e para o estudo', async () => {
    stubApi((call) =>
      call.path === '/api/repertoire/deviations'
        ? {
            color: 'white',
            marked_positions: 1,
            games_reached: 3,
            total: 1,
            limit: 20,
            offset: 0,
            index: IDLE,
            deviations: [
              {
                game: {
                  id: 481,
                  end_time: '2026-12-02T20:15:00Z',
                  opponent: 'carol',
                  result: 'loss',
                  time_class: 'rapid',
                },
                ply: 3,
                move_number: 2,
                line: [
                  { uci: 'd2d4', san: 'd4' },
                  { uci: 'd7d5', san: 'd5' },
                ],
                played: { uci: 'a2a3', san: 'a3' },
                expected: { uci: 'c1f4', san: 'Bf4' },
              },
            ],
          }
        : undefined,
    )
    renderApp('/aberturas?color=white&view=deviations')

    expect(await screen.findByRole('link', { name: /Ver na partida/ })).toHaveAttribute(
      'href',
      '/partidas/481?ply=3',
    )
    expect(screen.getByRole('link', { name: /Estudar a posição/ })).toHaveAttribute(
      'href',
      '/aberturas?color=white&line=d2d4%2Cd7d5',
    )
  })
})

describe('Aberturas: lista do repertório', () => {
  const entry = {
    line: [
      { uci: 'd2d4', san: 'd4' },
      { uci: 'd7d5', san: 'd5' },
    ],
    fen: 'rnbqkbnr/ppp1pppp/8/3p4/3P4/8/PPP1PPPP/RNBQKBNR w KQkq - 0 2',
    move: { uci: 'c1f4', san: 'Bf4' },
    opening: { eco: 'D00', name: "Queen's Pawn Game", family: "Queen's Pawn Game" },
    followed: 84,
    deviated: 1,
    updated_at: '2026-12-08T14:30:00Z',
  }

  it('mostra as marcas, abre a posição e remove', async () => {
    let entries = [entry]
    const calls = stubApi((call) => {
      if (call.path !== '/api/repertoire') return undefined
      if (call.method === 'DELETE') {
        entries = []
        return { removed: true }
      }
      return { color: 'white', entries, index: IDLE }
    })
    renderApp('/aberturas?color=white&view=repertoire&time_class=rapid')

    const list = await screen.findByRole('list', { name: 'Posições marcadas' })
    expect(within(list).getByText('1. d4 d5')).toBeInTheDocument()
    expect(within(list).getByText('2. Bf4')).toBeInTheDocument()
    expect(within(list).getByText("Queen's Pawn Game")).toBeInTheDocument()
    expect(within(list).getByText(/Seguiu em 84 partidas · desviou em 1 partida/)).toBeInTheDocument()
    expect(within(list).getByRole('link', { name: /Abrir na árvore/ })).toHaveAttribute(
      'href',
      '/aberturas?color=white&line=d2d4%2Cd7d5&time_class=rapid',
    )
    // Não é filtrado: os filtros de período somem, mas seguem na URL.
    expect(screen.queryByLabelText('Controle de tempo')).not.toBeInTheDocument()
    const read = calls.find((c) => c.path === '/api/repertoire')!
    expect([...read.params]).toEqual([['color', 'white']])

    fireEvent.click(within(list).getByRole('button', { name: /Remover marca/ }))
    expect(await screen.findByText(/Nenhum lance marcado de brancas/)).toBeInTheDocument()
    expect(screen.getByText('Marca removida: 2. Bf4.')).toBeInTheDocument()
    expect(calls.find((c) => c.method === 'DELETE')!.params.get('line')).toBe('d2d4,d7d5')
  })

  it('troca de cor pela URL, mostra erro e tenta de novo', async () => {
    let fail = true
    const calls = stubApi((call) => {
      if (call.path !== '/api/repertoire') return undefined
      if (fail) return json({ error: { code: 'internal_error', message: 'Sem repertório.' } }, 500)
      return { color: call.params.get('color'), entries: [], index: IDLE }
    })
    renderApp('/aberturas?color=white&view=repertoire')

    expect(await screen.findByText('Sem repertório.')).toBeInTheDocument()
    fail = false
    fireEvent.click(screen.getByRole('button', { name: 'Tentar de novo' }))
    expect(await screen.findByText(/Nenhum lance marcado de brancas/)).toBeInTheDocument()

    fireEvent.change(screen.getByLabelText('Jogando de'), { target: { value: 'black' } })
    expect(location).toBe('/aberturas?color=black&view=repertoire')
    expect(await screen.findByText(/Nenhum lance marcado de pretas/)).toBeInTheDocument()
    expect(calls.at(-1)!.params.get('color')).toBe('black')
  })
})

describe('Aberturas: preenchimento do índice', () => {
  it('avisa, atualiza os números sozinho e para de consultar ao terminar', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    let index: IndexStatus = { state: 'running', total_games: 10, pending_games: 3 }
    const calls = stubApi((call) => {
      if (call.path === '/api/openings/index') return { index }
      if (call.path === '/api/openings/position') {
        const games = 10 - index.pending_games
        return position({ index, stats: { ...position().stats, games } })
      }
      return undefined
    })
    const count = (path: string) => calls.filter((c) => c.path === path).length
    renderApp('/aberturas?color=white&line=')

    expect(await screen.findByText('Preparando suas aberturas…')).toBeInTheDocument()
    expect(await screen.findByText(/^7 partidas · /)).toBeInTheDocument()

    index = { state: 'idle', total_games: 10, pending_games: 0 }
    await act(() => vi.advanceTimersByTimeAsync(3100))
    expect(await screen.findByText(/^10 partidas · /)).toBeInTheDocument()
    expect(screen.queryByText('Preparando suas aberturas…')).not.toBeInTheDocument()

    const after = [count('/api/openings/index'), count('/api/openings/position')]
    await act(() => vi.advanceTimersByTimeAsync(10_000))
    expect([count('/api/openings/index'), count('/api/openings/position')]).toEqual(after)
  })
})

describe('Nomes de abertura da etapa 4', () => {
  it('o link do Painel leva à lista com o nome exato', async () => {
    const name = "Réti Opening: King's Indian Attack, with c4 & d3+"
    const record = { total: 1, wins: 1, draws: 0, losses: 0, score: 1, most_played_opening: null }
    const calls = stubApi((call) => {
      if (call.path === '/api/stats/summary') {
        return { ...record, by_color: { white: record, black: record } }
      }
      if (call.path === '/api/stats/openings') {
        return {
          openings: [
            { name, eco: 'A07', color: 'white', games: 1, wins: 1, draws: 0, losses: 0, score: 1 },
          ],
        }
      }
      if (call.path === '/api/games') return { total: 0, limit: 20, offset: 0, games: [] }
      if (call.path.startsWith('/api/') && call.path !== '/api/health') {
        return json({ error: { code: 'internal_error', message: 'sem simulação' } }, 500)
      }
      return undefined
    })
    renderApp('/')

    fireEvent.click(await screen.findByRole('link', { name }))
    await screen.findByText('Nenhuma partida com esses filtros')
    const games = calls.find((c) => c.path === '/api/games' && c.params.has('opening'))!
    expect(games.params.get('opening')).toBe(name)
    expect(screen.getByLabelText('Abertura')).toHaveValue(name)
  })
})

describe('Aberturas: cartões do ranking, estilo', () => {
  const css = readFileSync(`${process.cwd()}/src/styles/openings.css`, 'utf8')
  const block = (query: string) => {
    const start = css.indexOf(`@media ${query} {`)
    expect(start, query).toBeGreaterThan(-1)
    return css.slice(start, css.indexOf('\n}\n', start))
  }

  it('a miniatura diminui no celular: 84 px até 480 px e 72 px até 360 px', () => {
    expect(css).toMatch(/\.opening-mini \{[^}]*width:\s*112px/)
    expect(block('(max-width: 480px)')).toMatch(/\.opening-mini \{[^}]*width:\s*84px/)
    expect(block('(max-width: 360px)')).toMatch(/\.opening-mini \{[^}]*width:\s*72px/)
  })

  it('o aproveitamento fica na linha da barra entre 361 e 640 px, empilhado abaixo disso', () => {
    expect(block('(min-width: 361px) and (max-width: 640px)')).toMatch(/\.opening-score \{[^}]*flex-direction:\s*row/)
    expect(css).toMatch(/\.opening-games,\s*\.opening-score,\s*\.opening-repertoire \{[^}]*flex-direction:\s*column/)
  })

  it('a miniatura é um SVG que se ajusta à largura, sem o carregamento preguiçoso antigo', () => {
    expect(css).toMatch(/\.mini-board \{[^}]*width:\s*100%/)
    expect(css).not.toContain('lazy-board')
  })
})
