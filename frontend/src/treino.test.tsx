// Etapa 5: tela de Treino (fila, puzzle, mapa, trilha, estatísticas).
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter, useLocation, useNavigate } from 'react-router'
import { Chessboard } from 'react-chessboard'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { App } from './App'
import type {
  Generation,
  PuzzleAttempt,
  PuzzleItem,
  Trail,
  TrainingMap,
  TrainingQueue,
  TrainingStats,
} from './api/types'
import { readFileSync } from 'node:fs'
import { daysBetween, lineText, localToday, readTrainingParams, trainingLink } from './training'

vi.mock('react-chessboard', () => {
  const calls: any[] = []
  function ChessboardMock(props: any) {
    calls.push(props.options)
    return null
  }
  ;(ChessboardMock as any).calls = calls
  return { Chessboard: ChessboardMock }
})
const board = () => ((Chessboard as any).calls as any[]).at(-1)

const json = (data: unknown, status = 200) =>
  new Response(JSON.stringify(data), { status, headers: { 'Content-Type': 'application/json' } })

const IDLE: Generation = { state: 'idle', total: 10, pending: 0, error: null, skipped: 0 }
const TODAY = localToday()

function puzzle(overrides: Partial<PuzzleItem> = {}): PuzzleItem {
  return {
    id: 17,
    kind: 'own_mistake',
    game_id: 444,
    ply: 6,
    move_number: 3,
    fen: 'r1bqkbnr/pppp1ppp/2n5/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR b KQkq - 3 3',
    epd: 'r1bqkbnr/pppp1ppp/2n5/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR b KQkq -',
    color: 'black',
    last_move: { uci: 'd1h5', san: 'Qh5' },
    phase: 'opening',
    theme: 'mate',
    loss: 52.7,
    classification: 'blunder',
    opening: { eco: 'C20', name: 'Wayward Queen Attack', family: 'Kings Pawn Opening', in_theory: true, line: 'e2e4' },
    locked: false,
    progress: null,
    ...overrides,
  }
}
const SECOND = puzzle({
  id: 18,
  game_id: 445,
  ply: 31,
  move_number: 16,
  color: 'white',
  fen: 'r2qkb1r/ppp2ppp/2n1bn2/3pp3/3PP3/2N2N2/PPP1BPPP/R1BQK2R w KQkq - 0 7',
  phase: 'middlegame',
  theme: 'hanging',
  opening: { eco: null, name: 'Outra Abertura', family: 'Outra', in_theory: false, line: '' },
})
const PROMO = puzzle({
  id: 19,
  game_id: 446,
  ply: 71,
  move_number: 36,
  color: 'white',
  fen: '8/P7/8/8/8/8/k1K5/8 w - - 0 1',
  phase: 'endgame',
  theme: 'other',
  last_move: null,
  opening: null,
  locked: true,
})
const ALL = [puzzle(), SECOND, PROMO]

const PROGRESS = { state: 'learning' as const, box: 1, due_on: '', attempts: 1, hits: 0, last_on: TODAY }

function detail(p: PuzzleItem, generation = IDLE) {
  return {
    generation,
    today: TODAY,
    thresholds: { inaccuracy: 5, mistake: 10, blunder: 20 },
    puzzle: p,
    game: { id: p.game_id, url: 'https://www.chess.com/game/live/1', end_time: '2026-12-02T20:15:00Z', opponent: 'adversario', result: 'loss', time_class: 'rapid' },
    engine: { version: 'Stockfish 16', depth: 14 },
  }
}

function wrongAttempt(p: PuzzleItem, counted = true): PuzzleAttempt {
  return {
    puzzle_id: p.id, correct: false, gave_up: false, counted, move: null, solution: null, line: null, mistake: null,
    progress: { ...PROGRESS, due_on: '2999-01-01' }, today: TODAY,
  }
}
function rightAttempt(p: PuzzleItem, over: Partial<PuzzleAttempt> = {}): PuzzleAttempt {
  const line = [{ uci: 'g7g6', san: 'g6' }, { uci: 'h5f3', san: 'Qf3' }, { uci: 'g8f6', san: 'Nf6' }]
  return {
    puzzle_id: p.id, correct: true, gave_up: false, counted: true, move: line[0], solution: line[0], line,
    mistake: { uci: 'g8f6', san: 'Nf6' },
    progress: { state: 'reviewing', box: 2, due_on: '2999-01-01', attempts: 1, hits: 1, last_on: TODAY },
    today: TODAY, ...over,
  }
}

interface Call { method: string; path: string; params: URLSearchParams; body: any }
type Handler = (call: Call) => unknown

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
      const found = call.path.match(/^\/api\/puzzles\/(\d+)$/)
      if (found) {
        const p = ALL.find((x) => x.id === Number(found[1]))
        return p ? json(detail(p)) : json({ error: { code: 'puzzle_not_found', message: 'Puzzle não encontrado.' } }, 404)
      }
      if (call.path === '/api/training/queue') return json(queue())
      throw new Error(`Unexpected request: ${call.method} ${call.path}`)
    }),
  )
  return calls
}

function queue(over: Partial<TrainingQueue> = {}): TrainingQueue {
  return {
    generation: IDLE,
    today: TODAY,
    counts: { due: 1, new_available: 1, new_today: 2, new_per_day: 5 },
    items: [puzzle({ progress: { ...PROGRESS, due_on: TODAY } }), SECOND],
    ...over,
  }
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

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

const attempts = (calls: Call[]) => calls.filter((c) => c.method === 'POST')

describe('Treino: fila de hoje', () => {
  it('mostra os contadores e a fila, e manda a data local', async () => {
    const calls = stubApi()
    renderApp('/treino')

    expect(await screen.findByText('Para rever')).toBeInTheDocument()
    const counts = screen.getByText('Para rever').closest('div')!
    expect(counts).toHaveTextContent('1')
    expect(screen.getByText('Novos já feitos').closest('div')).toHaveTextContent('2 de 5')
    const list = screen.getByRole('list', { name: 'Fila de hoje' })
    expect(within(list).getAllByRole('listitem')).toHaveLength(2)
    // O tema não aparece na fila (seria uma dica).
    expect(within(list).queryByText(/Mate/)).not.toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Começar o treino' })).toHaveAttribute('href', '/treino?puzzle=17')

    expect(calls.find((c) => c.path === '/api/training/queue')!.params.get('today')).toBe(TODAY)
    expect(TODAY).toMatch(/^\d{4}-\d{2}-\d{2}$/)
  })

  it('sem partida analisada explica e leva ao Painel', async () => {
    stubApi((call) =>
      call.path === '/api/training/queue'
        ? queue({ generation: { ...IDLE, total: 0 }, items: [], counts: { due: 0, new_available: 0, new_today: 0, new_per_day: 5 } })
        : undefined,
    )
    renderApp('/treino')
    expect(await screen.findByText('Você ainda não tem partidas analisadas')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Ir para o Painel' })).toHaveAttribute('href', '/')
    expect(screen.queryByRole('link', { name: 'Começar o treino' })).not.toBeInTheDocument()
  })

  it('fila vazia com tudo gerado diz que não há nada para hoje', async () => {
    stubApi((call) =>
      call.path === '/api/training/queue'
        ? queue({ items: [], counts: { due: 0, new_available: 0, new_today: 5, new_per_day: 5 } })
        : undefined,
    )
    renderApp('/treino')
    expect(await screen.findByText(/Você já fez os novos de hoje/)).toBeInTheDocument()
  })

  it('mostra o erro da API e tenta de novo', async () => {
    let fail = true
    stubApi((call) => {
      if (call.path !== '/api/training/queue') return undefined
      return fail ? json({ error: { code: 'internal_error', message: 'Deu ruim.' } }, 500) : queue()
    })
    renderApp('/treino')
    expect(await screen.findByText('Deu ruim.')).toBeInTheDocument()
    fail = false
    fireEvent.click(screen.getByRole('button', { name: 'Tentar de novo' }))
    expect(await screen.findByRole('list', { name: 'Fila de hoje' })).toBeInTheDocument()
  })

  it('erro de rede na consulta do aviso de geração avisa e tenta de novo', async () => {
    let caiu = true
    stubApi((call) => {
      if (call.path === '/api/training/queue') {
        if (caiu) throw new Error('rede caiu')
        return queue()
      }
      return undefined
    })
    renderApp('/treino')
    expect(await screen.findByText('Não foi possível falar com o servidor.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Tentar de novo' })).toBeInTheDocument()
    caiu = false
    fireEvent.click(screen.getByRole('button', { name: 'Tentar de novo' }))
    expect(await screen.findByRole('list', { name: 'Fila de hoje' })).toBeInTheDocument()
  })

  it('avisa que a geração parou por erro', async () => {
    stubApi((call) =>
      call.path === '/api/training/queue'
        ? queue({ generation: { state: 'failed', total: 10, pending: 4, error: 'engine_not_found', skipped: 0 } })
        : undefined,
    )
    renderApp('/treino')
    expect(await screen.findByText('A criação dos puzzles parou por erro')).toBeInTheDocument()
    expect(screen.getByText(/Stockfish não foi encontrado/)).toBeInTheDocument()
  })

  it('avisa durante a geração, atualiza sozinho e para de consultar ao terminar', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    let generation: Generation = { state: 'running', total: 10, pending: 6, error: null, skipped: 0 }
    let items = [SECOND]
    const calls = stubApi((call) =>
      call.path === '/api/training/queue' ? queue({ generation, items }) : undefined,
    )
    const count = () => calls.filter((c) => c.path === '/api/training/queue').length
    renderApp('/treino')

    expect(await screen.findByText('Preparando seus puzzles…')).toBeInTheDocument()
    expect(screen.getAllByRole('listitem')).toHaveLength(1)

    generation = IDLE
    items = [puzzle(), SECOND]
    await act(() => vi.advanceTimersByTimeAsync(3100))
    await waitFor(() => expect(screen.getAllByRole('listitem')).toHaveLength(2))
    expect(screen.queryByText('Preparando seus puzzles…')).not.toBeInTheDocument()

    const after = count()
    await act(() => vi.advanceTimersByTimeAsync(10_000))
    expect(count()).toBe(after)
  })
})

describe('Treino: resolver o puzzle', () => {
  it('orienta pela cor, esconde o tema, erra sem revelar a solução e acerta de primeira tentativa', async () => {
    const calls = stubApi((call) => {
      if (call.method !== 'POST') return undefined
      return call.body.move === 'g7g6' ? rightAttempt(puzzle()) : wrongAttempt(puzzle())
    })
    renderApp('/treino?puzzle=17')

    expect(await screen.findByRole('heading', { name: 'Qual é o melhor lance?' })).toBeInTheDocument()
    expect(board().boardOrientation).toBe('black')
    expect(board().position).toBe(puzzle().fen)
    expect(screen.queryByText('Mate')).not.toBeInTheDocument()
    expect(screen.getByRole('link', { name: '← Voltar' })).toHaveAttribute('href', '/treino')

    // Lance errado, por teclado: escolher e confirmar.
    fireEvent.change(screen.getByLabelText('Seu lance'), { target: { value: 'g8f6' } })
    expect(attempts(calls)).toHaveLength(0) // escolher não envia
    fireEvent.click(screen.getByRole('button', { name: 'Jogar este lance' }))
    expect(await screen.findByText(/não é o melhor lance/)).toBeInTheDocument()
    expect(attempts(calls)[0].body).toEqual({ move: 'g8f6', today: TODAY })
    expect(screen.getByText('Nf6', { selector: 'strong' })).toBeInTheDocument()
    expect(screen.queryByText('A solução')).not.toBeInTheDocument()
    expect(screen.queryByText(/Melhor lance:/)).not.toBeInTheDocument()
    expect(board().position).toBe(puzzle().fen) // volta à posição do puzzle
    expect(screen.getByText(/Este erro foi registrado: o puzzle volta/)).toBeInTheDocument()

    // Tenta de novo, agora no tabuleiro (clique origem e destino chega como onPieceDrop/ onSquareClick).
    act(() => {
      expect(board().onPieceDrop({ sourceSquare: 'g7', targetSquare: 'g6' })).toBe(true)
    })
    expect(await screen.findByText('A solução')).toBeInTheDocument()
    expect(attempts(calls)[1].body).toEqual({ move: 'g7g6', today: TODAY })
    expect(screen.getByText('Acertou!')).toBeInTheDocument()
    expect(screen.getByText('3... g6 4. Qf3 Nf6')).toBeInTheDocument()
    expect(screen.getByText('Mate', { selector: '.badge' })).toBeInTheDocument()
    expect(screen.getByText('Abertura', { selector: '.badge' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Ver na partida' })).toHaveAttribute('href', '/partidas/444?ply=6')
    // Depois de resolvido, o tabuleiro é só leitura.
    expect(board().allowDragging).toBe(false)
  })

  it('"ver solução" envia give_up, mostra a solução e conta como erro', async () => {
    const calls = stubApi((call) =>
      call.method === 'POST'
        ? rightAttempt(puzzle(), { correct: false, gave_up: true, move: null, progress: { ...PROGRESS, due_on: '2999-01-01' } })
        : undefined,
    )
    renderApp('/treino?puzzle=17')
    fireEvent.click(await screen.findByRole('button', { name: /Ver solução \(conta como erro\)/ }))
    expect(await screen.findByText('Melhor lance:')).toBeInTheDocument()
    expect(attempts(calls)[0].body).toEqual({ give_up: true, today: TODAY })
    expect(screen.getByText(/Conta como erro/)).toBeInTheDocument()
    // Desistir mostra a posição do puzzle com a seta no lance certo.
    expect(board().position).toBe(puzzle().fen)
    expect(board().arrows).toHaveLength(1)
  })

  it('promoção pelo tabuleiro abre o seletor e a escolha da dama envia a7a8q', async () => {
    const calls = stubApi((call) => (call.method === 'POST' ? wrongAttempt(PROMO) : undefined))
    renderApp('/treino?puzzle=19')
    await screen.findByRole('heading', { name: 'Qual é o melhor lance?' })
    expect(board().boardOrientation).toBe('white')
    act(() => {
      // O lance só sai depois da escolha da peça: o arrastar volta a peça.
      expect(board().onPieceDrop({ sourceSquare: 'a7', targetSquare: 'a8' })).toBe(false)
    })
    expect(attempts(calls)).toHaveLength(0)
    const dialog = await screen.findByRole('dialog', { name: 'Escolha a peça da promoção' })
    fireEvent.click(within(dialog).getByRole('button', { name: /Dama/ }))
    await waitFor(() => expect(attempts(calls)).toHaveLength(1))
    expect(attempts(calls)[0].body.move).toBe('a7a8q')
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })

  it.each([
    ['Torre', 'a7a8r'],
    ['Bispo', 'a7a8b'],
    ['Cavalo', 'a7a8n'],
  ])('subpromoção em puzzle: %s envia %s', async (name, uci) => {
    const calls = stubApi((call) => (call.method === 'POST' ? wrongAttempt(PROMO) : undefined))
    renderApp('/treino?puzzle=19')
    await screen.findByRole('heading', { name: 'Qual é o melhor lance?' })
    act(() => {
      board().onPieceDrop({ sourceSquare: 'a7', targetSquare: 'a8' })
    })
    const dialog = await screen.findByRole('dialog', { name: 'Escolha a peça da promoção' })
    fireEvent.click(within(dialog).getByRole('button', { name: new RegExp(name) }))
    await waitFor(() => expect(attempts(calls)).toHaveLength(1))
    expect(attempts(calls)[0].body.move).toBe(uci)
  })

  it('cancelar a promoção (Esc) não envia nada e deixa jogar de novo', async () => {
    const calls = stubApi((call) => (call.method === 'POST' ? wrongAttempt(PROMO) : undefined))
    renderApp('/treino?puzzle=19')
    await screen.findByRole('heading', { name: 'Qual é o melhor lance?' })
    act(() => {
      board().onPieceDrop({ sourceSquare: 'a7', targetSquare: 'a8' })
    })
    const dialog = await screen.findByRole('dialog', { name: 'Escolha a peça da promoção' })
    fireEvent.keyDown(dialog, { key: 'Escape' })
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    expect(attempts(calls)).toHaveLength(0)
  })

  it('pelo seletor de lances (teclado) as quatro promoções existem e a subpromoção é enviada', async () => {
    const calls = stubApi((call) => (call.method === 'POST' ? wrongAttempt(PROMO) : undefined))
    renderApp('/treino?puzzle=19')
    const select = await screen.findByLabelText('Seu lance')
    const labels = within(select).getAllByRole('option').map((o) => o.textContent)
    for (const san of ['a8=Q', 'a8=R', 'a8=B', 'a8=N']) expect(labels.some((l) => l?.startsWith(san))).toBe(true)
    fireEvent.change(select, { target: { value: 'a7a8n' } })
    fireEvent.click(screen.getByRole('button', { name: 'Jogar este lance' }))
    await waitFor(() => expect(attempts(calls)).toHaveLength(1))
    expect(attempts(calls)[0].body.move).toBe('a7a8n')
  })

  it('puzzle trancado avisa, mas pode ser treinado', async () => {
    stubApi()
    renderApp('/treino?puzzle=19')
    expect(await screen.findByText(/ainda não foi liberado na trilha/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Jogar este lance' })).toHaveAttribute('aria-disabled', 'true') // só até escolher um lance
    expect(screen.getByLabelText('Seu lance')).toBeEnabled()
  })

  it('id inválido não chama a API; id desconhecido mostra "não encontrado"', async () => {
    const calls = stubApi()
    const view = renderApp('/treino?puzzle=abc')
    expect(await screen.findByText('Puzzle não encontrado')).toBeInTheDocument()
    expect(calls.some((c) => c.path.startsWith('/api/puzzles'))).toBe(false)
    view.unmount()

    renderApp('/treino?puzzle=999')
    expect(await screen.findByText('Puzzle não encontrado')).toBeInTheDocument()
    expect(calls.some((c) => c.path === '/api/puzzles/999')).toBe(true)
  })

  it('"próximo" abre o seguinte da fila, mantendo o resto da URL', async () => {
    const calls = stubApi((call) => (call.method === 'POST' ? rightAttempt(puzzle()) : undefined))
    renderApp('/treino?view=map&phase=opening&theme=mate&puzzle=17')
    await screen.findByRole('heading', { name: 'Qual é o melhor lance?' })
    expect(screen.getByRole('link', { name: '← Voltar' })).toHaveAttribute(
      'href',
      '/treino?view=map&phase=opening&theme=mate',
    )

    fireEvent.click(screen.getByRole('button', { name: /Ver solução/ }))
    fireEvent.click(await screen.findByRole('button', { name: 'Próximo puzzle da fila' }))
    // A fila traz o 17 (o atual) e o 18: abre o 18, nunca o mesmo.
    await waitFor(() => expect(location).toBe('/treino?view=map&phase=opening&theme=mate&puzzle=18'))
    expect(await screen.findByText('Você joga de brancas no lance 16.')).toBeInTheDocument()
    expect(calls.find((c) => c.path === '/api/training/queue')!.params.get('today')).toBe(TODAY)
  })

  it('a fila pedida por "próximo" e respondida depois de sair do puzzle não navega', async () => {
    let releaseQueue: (r: Response) => void = () => {}
    stubApi((call) => {
      if (call.method === 'POST') return rightAttempt(puzzle())
      if (call.path === '/api/training/queue') return new Promise<Response>((resolve) => (releaseQueue = resolve))
      return undefined
    })
    renderApp('/treino?puzzle=17')
    fireEvent.click(await screen.findByRole('button', { name: /Ver solução/ }))
    fireEvent.click(await screen.findByRole('button', { name: 'Próximo puzzle da fila' }))
    await waitFor(() => expect(releaseQueue).not.toBe(undefined))
    act(() => navigate('/treino?view=stats'))
    await act(async () => releaseQueue(json(queue())))
    expect(location).toBe('/treino?view=stats')
  })

  it('resposta atrasada de outro puzzle não sobrescreve o atual', async () => {
    let releaseFirst: (r: Response) => void = () => {}
    let releaseAttempt: (r: Response) => void = () => {}
    stubApi((call) => {
      if (call.path === '/api/puzzles/17' && call.method === 'GET') {
        return new Promise<Response>((resolve) => (releaseFirst = resolve))
      }
      if (call.method === 'POST') return new Promise<Response>((resolve) => (releaseAttempt = resolve))
      return undefined
    })
    renderApp('/treino?puzzle=17')
    await waitFor(() => expect(releaseFirst).not.toBe(undefined))
    act(() => navigate('/treino?puzzle=18'))
    expect(await screen.findByText('Você joga de brancas no lance 16.')).toBeInTheDocument()
    await act(async () => releaseFirst(json(detail(puzzle()))))
    expect(screen.getByText('Você joga de brancas no lance 16.')).toBeInTheDocument()
    expect(screen.queryByText('Você joga de pretas no lance 3.')).not.toBeInTheDocument()
    expect(board().boardOrientation).toBe('white')

    // Uma tentativa enviada no puzzle 18 e respondida depois de trocar para o 19 some.
    fireEvent.change(screen.getByLabelText('Seu lance'), { target: { value: 'd4e5' } })
    fireEvent.click(screen.getByRole('button', { name: 'Jogar este lance' }))
    await waitFor(() => expect(releaseAttempt).not.toBe(undefined))
    act(() => navigate('/treino?puzzle=19'))
    await screen.findByText('Você joga de brancas no lance 36.')
    await act(async () => releaseAttempt(json(rightAttempt(SECOND))))
    expect(screen.queryByText('Acertou!')).not.toBeInTheDocument()
    expect(screen.queryByText('A solução')).not.toBeInTheDocument()
  })
})

const TRAILS: Trail[] = [
  { phase: 'middlegame', theme: 'hanging', errors: 18, avg_loss: 27.4, total: 18, unlocked: 10, solved: 4, states: { new: 13, learning: 2, reviewing: 2, mastered: 1 }, due: 3 },
  { phase: 'opening', theme: 'mate', errors: 4, avg_loss: 40, total: 4, unlocked: 5, solved: 0, states: { new: 4, learning: 0, reviewing: 0, mastered: 0 }, due: 0 },
]
const MAP: TrainingMap = {
  generation: IDLE,
  today: TODAY,
  totals: { puzzles: 22, new: 17, learning: 2, reviewing: 2, mastered: 1, due: 3 },
  coverage: { errors: 190, puzzles: 22, discarded: 61 },
  unlock: { initial: 5, step: 5, per_solved: 3, new_per_day: 5 },
  trails: TRAILS,
}

describe('Treino: mapa e trilhas', () => {
  it('mostra "onde você mais erra" e as trilhas com progresso, e a trilha vai para a URL', async () => {
    const calls = stubApi((call) => {
      if (call.path === '/api/training/map') return MAP
      if (call.path === '/api/puzzles') {
        const offset = Number(call.params.get('offset'))
        return {
          generation: IDLE, today: TODAY, thresholds: { inaccuracy: 5, mistake: 10, blunder: 20 }, total: 2, limit: 20, offset,
          items: [SECOND, { ...PROMO, locked: true }],
        }
      }
      return undefined
    })
    renderApp('/treino?view=map')

    const worst = await screen.findByRole('list', { name: 'Tipos de erro mais frequentes' })
    expect(within(worst).getAllByRole('listitem')[0]).toHaveTextContent('Peça pendurada · Meio-jogo')
    expect(within(worst).getAllByRole('listitem')[0]).toHaveTextContent('18 erros')
    expect(screen.getByRole('link', { name: 'Peça pendurada · Meio-jogo: 18 erros, 4 de 18 resolvidos, 10 liberados, 3 para rever' })).toBeInTheDocument()
    expect(screen.queryByRole('progressbar', { name: /Resolvidos:/ })).toBeNull()
    expect(calls.find((c) => c.path === '/api/training/map')!.params.get('today')).toBe(TODAY)

    fireEvent.click(screen.getAllByRole('link', { name: /Peça pendurada/ })[0])
    await screen.findByRole('list', { name: 'Puzzles da trilha' })
    expect(location).toBe('/treino?view=map&phase=middlegame&theme=hanging')
    const query = calls.find((c) => c.path === '/api/puzzles')!.params
    expect([query.get('phase'), query.get('theme'), query.get('sort'), query.get('today')]).toEqual(['middlegame', 'hanging', 'loss', TODAY])

    // Trancado: "Treinar este erro" continua disponível.
    const rows = screen.getAllByRole('listitem').filter((li) => li.className === 'puzzle-row')
    expect(within(rows[1]).getByText('Trancado')).toBeInTheDocument()
    expect(within(rows[1]).getByRole('link', { name: /Treinar este erro/ })).toHaveAttribute(
      'href',
      '/treino?view=map&phase=middlegame&theme=hanging&puzzle=19',
    )
    expect(within(rows[0]).getByRole('link', { name: /Resolver/ })).toBeInTheDocument()

    // Filtro por estado na URL; Voltar restaura.
    fireEvent.change(screen.getByLabelText('Mostrar'), { target: { value: 'learning' } })
    await waitFor(() => expect(location).toBe('/treino?view=map&phase=middlegame&theme=hanging&state=learning'))
    await waitFor(() => expect(calls.filter((c) => c.path === '/api/puzzles').at(-1)!.params.get('state')).toBe('learning'))
    act(() => navigate(-1))
    await waitFor(() => expect(screen.getByLabelText('Mostrar')).toHaveValue(''))
  })

  it('sem erros virando puzzle explica; sem análise manda para o Painel', async () => {
    stubApi((call) =>
      call.path === '/api/training/map'
        ? { ...MAP, trails: [], totals: { puzzles: 0, new: 0, learning: 0, reviewing: 0, mastered: 0, due: 0 }, coverage: { errors: 7, puzzles: 0, discarded: 7 } }
        : undefined,
    )
    const view = renderApp('/treino?view=map')
    expect(await screen.findByText('Nenhum erro virou puzzle ainda')).toBeInTheDocument()
    view.unmount()

    stubApi((call) => (call.path === '/api/training/map' ? { ...MAP, trails: [], generation: { ...IDLE, total: 0 } } : undefined))
    renderApp('/treino?view=map')
    expect(await screen.findByText('Você ainda não tem partidas analisadas')).toBeInTheDocument()
  })
})

describe('Treino: estatísticas', () => {
  const STATS: TrainingStats = {
    generation: IDLE,
    today: TODAY,
    reviewed: 48,
    correct: 33,
    accuracy: 0.6875,
    streak_days: 4,
    by_day: [
      { date: '2026-12-08', reviewed: 10, correct: 7 },
      { date: '2026-12-09', reviewed: 6, correct: 5 },
    ],
    by_theme: [{ theme: 'hanging', reviewed: 20, correct: 11, accuracy: 0.55 }],
  }

  it('mostra os números, o período na URL e manda days e today', async () => {
    const calls = stubApi((call) => (call.path === '/api/training/stats' ? STATS : undefined))
    renderApp('/treino?view=stats')
    expect(await screen.findByText('Aproveitamento', { selector: 'dt' })).toBeInTheDocument()
    expect(screen.getByText('Dias seguidos').closest('div')).toHaveTextContent('4')
    expect(screen.getByText('69%')).toBeInTheDocument()
    expect(screen.getByRole('row', { name: /Peça pendurada 11 de 20 55%/ })).toBeInTheDocument()
    expect(calls[calls.length - 1].params.get('days')).toBe('30')

    fireEvent.change(screen.getByLabelText('Período'), { target: { value: '90' } })
    await waitFor(() => expect(location).toBe('/treino?view=stats&days=90'))
    await waitFor(() => expect(calls.at(-1)!.params.get('days')).toBe('90'))
  })

  it('sem treino ainda mostra zeros e uma explicação', async () => {
    stubApi((call) =>
      call.path === '/api/training/stats'
        ? { ...STATS, reviewed: 0, correct: 0, accuracy: null, streak_days: 0, by_theme: [] }
        : undefined,
    )
    renderApp('/treino?view=stats')
    expect(await screen.findByText(/Você ainda não treinou neste período/)).toBeInTheDocument()
  })
})

describe('Treino: funções puras', () => {
  it('lê a URL ignorando valores inválidos e escreve só o que difere do padrão', () => {
    const t = readTrainingParams(new URLSearchParams('view=x&phase=opening&theme=zzz&state=new&page=-3&days=5&puzzle=7'))
    expect(t).toMatchObject({ view: 'today', trail: { phase: 'opening', theme: null }, state: 'new', page: 1, days: 30, puzzle: '7' })
    expect(trainingLink({})).toBe('/treino')
    expect(trainingLink({ view: 'map', trail: { phase: 'endgame', theme: 'pin' }, page: 2, puzzle: 5 })).toBe(
      '/treino?view=map&phase=endgame&theme=pin&page=2&puzzle=5',
    )
  })

  it('a data local é a do calendário do usuário, não a UTC', () => {
    // 22h em UTC−3 já é o dia seguinte em UTC, mas ainda é o mesmo dia local.
    const local = new Date(2026, 11, 9, 22, 30)
    expect(localToday(local)).toBe('2026-12-09')
    expect(daysBetween('2026-12-09', '2026-12-10')).toBe(1)
  })

  it('a linha de solução leva número de lance e reticências quando começa pelas pretas', () => {
    const line = [{ uci: 'g7g6', san: 'g6' }, { uci: 'h5f3', san: 'Qf3' }, { uci: 'g8f6', san: 'Nf6' }]
    expect(lineText(line, 'black', 3)).toBe('3... g6 4. Qf3 Nf6')
    expect(lineText(line, 'white', 3)).toBe('3. g6 Qf3 4. Nf6')
    expect(lineText(line, 'black', null)).toBe('g6 Qf3 Nf6')
  })
})


const EMPTY_COUNTS = { due: 0, new_available: 0, new_today: 0, new_per_day: 5 }
const LIST_EMPTY = { generation: IDLE, today: TODAY, thresholds: { inaccuracy: 5, mistake: 10, blunder: 20 }, total: 0, limit: 1, offset: 0, items: [] }

describe('Treino: falha de rede durante a geração', () => {
  const RUNNING: Generation = { state: 'running', total: 10, pending: 6, error: null, skipped: 0 }

  it('continua tentando com recuo, avisa a falta de conexão e some o aviso quando volta', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    let mode: 'ok' | 'down' = 'ok'
    let generation = RUNNING
    const calls = stubApi((call) => {
      if (call.path !== '/api/training/queue') return undefined
      if (mode === 'down') throw new TypeError('Failed to fetch')
      return queue({ generation })
    })
    const count = () => calls.filter((c) => c.path === '/api/training/queue').length
    renderApp('/treino')
    expect(await screen.findByText(/se atualizam sozinhos/)).toBeInTheDocument()

    mode = 'down'
    await act(() => vi.advanceTimersByTimeAsync(3100))
    expect(await screen.findByText('Sem conexão com o servidor')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Tentar de novo' })).toBeInTheDocument()
    // Não promete o que não está acontecendo.
    expect(screen.queryByText(/se atualizam sozinhos/)).not.toBeInTheDocument()

    // Recuo: 3 s depois da primeira falha, 6 s depois da segunda, 12 s depois da terceira.
    const n1 = count()
    await act(() => vi.advanceTimersByTimeAsync(3100))
    expect(count()).toBe(n1 + 1)
    await act(() => vi.advanceTimersByTimeAsync(4000))
    expect(count()).toBe(n1 + 1)
    await act(() => vi.advanceTimersByTimeAsync(2500))
    expect(count()).toBe(n1 + 2)
    await act(() => vi.advanceTimersByTimeAsync(10_000))
    expect(count()).toBe(n1 + 2)
    await act(() => vi.advanceTimersByTimeAsync(2500))
    expect(count()).toBe(n1 + 3)

    // Volta: o aviso some e a geração segue acompanhada.
    mode = 'ok'
    generation = { ...RUNNING, pending: 3 }
    await act(() => vi.advanceTimersByTimeAsync(25_000))
    await waitFor(() => expect(screen.queryByText('Sem conexão com o servidor')).not.toBeInTheDocument())
    expect(screen.getByText(/7 de 10 partidas analisadas/)).toBeInTheDocument()
    expect(screen.getByText(/se atualizam sozinhos/)).toBeInTheDocument()
  })

  it('"Tentar de novo" consulta na hora', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    let down = false
    const calls = stubApi((call) => {
      if (call.path !== '/api/training/queue') return undefined
      if (down) throw new TypeError('Failed to fetch')
      return queue({ generation: RUNNING })
    })
    renderApp('/treino')
    await screen.findByText(/se atualizam sozinhos/)
    down = true
    await act(() => vi.advanceTimersByTimeAsync(3100))
    await screen.findByText('Sem conexão com o servidor')
    down = false
    const before = calls.length
    fireEvent.click(screen.getByRole('button', { name: 'Tentar de novo' }))
    await waitFor(() => expect(calls.length).toBeGreaterThan(before))
    await waitFor(() => expect(screen.queryByText('Sem conexão com o servidor')).not.toBeInTheDocument())
  })

  it('idle com pendência que não passa deixa de prometer atualização e oferece verificar de novo', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const calls = stubApi((call) =>
      call.path === '/api/training/queue' ? queue({ generation: { ...IDLE, pending: 4 } }) : undefined,
    )
    renderApp('/treino')
    expect(await screen.findByText('Preparando seus puzzles…')).toBeInTheDocument()
    expect(screen.getByText(/se atualizam sozinhos/)).toBeInTheDocument()
    // Cada consulta precisa de um `act` próprio para o React agendar a seguinte.
    for (let i = 0; i < 12; i++) await act(() => vi.advanceTimersByTimeAsync(3100))
    expect(calls.filter((c) => c.path === '/api/training/queue').length).toBeLessThanOrEqual(12)
    expect(await screen.findByText('Os puzzles ainda não ficaram prontos')).toBeInTheDocument()
    expect(screen.queryByText(/se atualizam sozinhos/)).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Verificar de novo' })).toBeInTheDocument()
  })
})

describe('Treino: erros de geração do contrato', () => {
  it('internal_error e partidas puladas têm texto próprio', async () => {
    stubApi((call) =>
      call.path === '/api/training/queue'
        ? queue({ generation: { state: 'failed', total: 10, pending: 4, error: 'internal_error', skipped: 0 } })
        : undefined,
    )
    const view = renderApp('/treino')
    expect(await screen.findByText(/falha inesperada/)).toBeInTheDocument()
    view.unmount()

    stubApi((call) =>
      call.path === '/api/training/queue'
        ? queue({ generation: { state: 'failed', total: 10, pending: 3, error: 'games_skipped', skipped: 3 } })
        : undefined,
    )
    renderApp('/treino')
    expect(await screen.findByText('Algumas partidas não viraram puzzle')).toBeInTheDocument()
    expect(screen.getByText(/3 partidas não puderam virar puzzle/)).toBeInTheDocument()
    // Não é parada total: a fila segue utilizável e não há aviso de erro grave.
    expect(screen.queryByText('A criação dos puzzles parou por erro')).not.toBeInTheDocument()
    expect(screen.getByRole('list', { name: 'Fila de hoje' })).toBeInTheDocument()
  })
})

describe('Treino: textos de borda', () => {
  it('geração com erro não promete que os puzzles vão aparecer (Hoje e Mapa)', async () => {
    const failed: Generation = { state: 'failed', total: 10, pending: 10, error: 'engine_not_found', skipped: 0 }
    stubApi((call) => {
      if (call.path === '/api/training/queue') return queue({ generation: failed, items: [], counts: EMPTY_COUNTS })
      if (call.path === '/api/training/map')
        return { ...MAP, generation: failed, trails: [], totals: { ...MAP.totals, puzzles: 0 }, coverage: { errors: 0, puzzles: 0, discarded: 0 } }
      return undefined
    })
    const view = renderApp('/treino')
    expect(await screen.findByText('A criação dos puzzles parou por erro')).toBeInTheDocument()
    expect(screen.queryByText(/assim que ficarem prontos|ainda estão sendo preparados|Volte amanhã/)).not.toBeInTheDocument()
    view.unmount()

    renderApp('/treino?view=map')
    expect(await screen.findByText('A criação dos puzzles parou por erro')).toBeInTheDocument()
    expect(screen.queryByText(/assim que ficarem prontos|ainda estão sendo preparados|sendo preparados/)).not.toBeInTheDocument()
    expect(screen.getByText(/A criação parou por erro; veja o aviso acima/)).toBeInTheDocument()
    expect(screen.queryByText('PUZZLE_MARGIN')).not.toBeInTheDocument() // o erro não é "nenhum lance único"
  })

  it('partidas analisadas e zero puzzle: explica e aponta PUZZLE_MARGIN, sem "volte amanhã"', async () => {
    stubApi((call) => {
      if (call.path === '/api/training/queue') return queue({ items: [], counts: EMPTY_COUNTS })
      if (call.path === '/api/puzzles') return LIST_EMPTY
      return undefined
    })
    renderApp('/treino')
    expect(await screen.findByText(/nenhum teve um único lance melhor|Nenhum erro das suas partidas teve/)).toBeInTheDocument()
    expect(screen.getByText('PUZZLE_MARGIN')).toBeInTheDocument()
    expect(screen.queryByText(/Volte amanhã/)).not.toBeInTheDocument()
  })

  it('fila vazia só porque a cota acabou (durante a regeração) não diz que não há puzzles prontos', async () => {
    stubApi((call) =>
      call.path === '/api/training/queue'
        ? queue({
            generation: { state: 'running', total: 10, pending: 5, error: null, skipped: 0 },
            items: [],
            counts: { due: 0, new_available: 0, new_today: 5, new_per_day: 5 },
          })
        : undefined,
    )
    renderApp('/treino')
    expect(await screen.findByText(/Você já fez os novos de hoje/)).toBeInTheDocument()
    expect(screen.queryByText(/Ainda não há puzzles prontos/)).not.toBeInTheDocument()
  })

  it('novos feitos acima da cota aparecem como "(+N fora da fila)"', async () => {
    stubApi((call) =>
      call.path === '/api/training/queue'
        ? queue({ counts: { due: 0, new_available: 2, new_today: 8, new_per_day: 5 } })
        : undefined,
    )
    renderApp('/treino')
    expect(await screen.findByText('Novos já feitos')).toBeInTheDocument()
    expect(screen.getByText('Novos já feitos').closest('div')).toHaveTextContent('5 de 5 (+3 fora da fila)')
    expect(screen.getByText('Novos já feitos').closest('div')).not.toHaveTextContent('8 de 5')
  })
})

describe('Treino: foco do teclado e puzzle já treinado hoje', () => {
  it('o botão de enviar não perde o foco ao enviar e o resultado recebe o foco ao terminar', async () => {
    let release: (r: Response) => void = () => undefined
    stubApi((call) => {
      if (call.method !== 'POST') return undefined
      return new Promise<Response>((resolve) => (release = resolve)) as unknown as Response
    })
    renderApp('/treino?puzzle=17')
    await screen.findByLabelText('Seu lance')
    fireEvent.change(screen.getByLabelText('Seu lance'), { target: { value: 'g7g6' } })
    const button = screen.getByRole('button', { name: 'Jogar este lance' })
    button.focus()
    fireEvent.click(button)
    await screen.findByText('Conferindo o lance…')
    // Enquanto confere, o botão continua no DOM, focado e sem `disabled`.
    expect(button).toHaveFocus()
    expect(button).not.toBeDisabled()
    expect(button).toHaveAttribute('aria-disabled', 'true')

    await act(async () => release(json(rightAttempt(puzzle()))))
    const title = await screen.findByRole('heading', { name: 'A solução' })
    await waitFor(() => expect(title).toHaveFocus())
  })

  it('depois de um lance errado o foco continua no botão', async () => {
    stubApi((call) => (call.method === 'POST' ? wrongAttempt(puzzle()) : undefined))
    renderApp('/treino?puzzle=17')
    await screen.findByLabelText('Seu lance')
    fireEvent.change(screen.getByLabelText('Seu lance'), { target: { value: 'g8f6' } })
    const button = screen.getByRole('button', { name: 'Jogar este lance' })
    button.focus()
    fireEvent.click(button)
    await screen.findByText(/não é o melhor lance/)
    expect(button).toHaveFocus()
    expect(button).toBeInTheDocument()
  })

  it('puzzle cuja tentativa de hoje já contou avisa, e "ver solução" não diz que conta como erro', async () => {
    stubApi((call) => {
      const m = call.path.match(/^\/api\/puzzles\/17$/)
      return m ? detail(puzzle({ progress: { ...PROGRESS, due_on: '2999-01-01' } })) : undefined
    })
    renderApp('/treino?puzzle=17')
    expect(await screen.findByText(/Você já treinou este puzzle hoje/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Ver solução' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /conta como erro/ })).not.toBeInTheDocument()
  })

  it('puzzle novo ou de outro dia não mostra o aviso', async () => {
    stubApi((call) =>
      call.path === '/api/puzzles/17'
        ? detail(puzzle({ progress: { ...PROGRESS, last_on: '2000-01-01', due_on: TODAY } }))
        : undefined,
    )
    renderApp('/treino?puzzle=17')
    await screen.findByLabelText('Seu lance')
    expect(screen.queryByText(/Você já treinou este puzzle hoje/)).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Ver solução (conta como erro)' })).toBeInTheDocument()
  })
})

describe('Treino: Voltar e gráfico', () => {
  it('"← Voltar" desfaz a navegação quando veio do app, sem empilhar histórico', async () => {
    stubApi()
    render(
      <MemoryRouter initialEntries={['/treino', '/treino?puzzle=17']} initialIndex={1}>
        <App />
        <Probe />
      </MemoryRouter>,
    )
    fireEvent.click(await screen.findByRole('link', { name: '← Voltar' }))
    await waitFor(() => expect(location).toBe('/treino'))
    // Se tivesse empilhado, não haveria o que avançar; voltando no histórico, o puzzle ainda está à frente.
    act(() => navigate(1))
    await waitFor(() => expect(location).toBe('/treino?puzzle=17'))
  })

  it('"← Voltar" numa URL aberta direto leva à tela de origem', async () => {
    stubApi()
    renderApp('/treino?puzzle=17')
    fireEvent.click(await screen.findByRole('link', { name: '← Voltar' }))
    await waitFor(() => expect(location).toBe('/treino'))
  })

  it('o gráfico de estatísticas tem legenda e extremos do eixo', async () => {
    stubApi((call) =>
      call.path === '/api/training/stats'
        ? {
            generation: IDLE, today: TODAY, reviewed: 3, correct: 2, accuracy: 0.66, streak_days: 1,
            by_day: [
              { date: '2026-12-08', reviewed: 1, correct: 0 },
              { date: '2026-12-09', reviewed: 2, correct: 2 },
            ],
            by_theme: [],
          }
        : undefined,
    )
    renderApp('/treino?view=stats')
    expect(await screen.findByText('Acertos de primeira', { selector: 'li' })).toBeVisible()
    expect(screen.getByText('Treinados no dia', { selector: 'li' })).toBeVisible()
    expect(screen.getByText(/Dia com mais treino: 2/)).toBeInTheDocument()
  })
})

describe('Treino: hoje com números grandes, progresso e sequência', () => {
  const stats = (streak: number) => ({ generation: IDLE, today: TODAY, reviewed: 0, correct: 0, accuracy: null, streak_days: streak, by_day: [], by_theme: [] })

  it('mostra a barra dos novos de hoje e a sequência', async () => {
    const calls = stubApi((call) => (call.path === '/api/training/stats' ? stats(3) : undefined))
    renderApp('/treino')
    const bar = await screen.findByRole('progressbar', { name: 'Novos de hoje' })
    expect(bar).toHaveAttribute('max', '5')
    expect(bar).toHaveValue(2)
    expect(await screen.findByText('Sequência: 3 dias seguidos.')).toBeInTheDocument()
    expect(screen.getByText('Para rever').closest('dl')).toHaveClass('train-counts-big')
    const call = calls.find((c) => c.path === '/api/training/stats')!
    expect([call.params.get('days'), call.params.get('today')]).toEqual(['30', TODAY])
  })

  it('a barra não passa do total quando há novos fora da fila, e 1 dia usa o singular', async () => {
    stubApi((call) => {
      if (call.path === '/api/training/stats') return stats(1)
      if (call.path === '/api/training/queue') return queue({ counts: { due: 0, new_available: 0, new_today: 8, new_per_day: 5 } })
      return undefined
    })
    renderApp('/treino')
    const bar = await screen.findByRole('progressbar', { name: 'Novos de hoje' })
    expect(bar).toHaveAttribute('value', '5')
    expect(await screen.findByText('Sequência: 1 dia seguido.')).toBeInTheDocument()
  })

  it('sequência zerada convida a começar e erro nas estatísticas some sem avisar', async () => {
    stubApi((call) => (call.path === '/api/training/stats' ? stats(0) : undefined))
    renderApp('/treino')
    expect(await screen.findByText('Sequência: resolva um puzzle hoje para começar uma.')).toBeInTheDocument()
  })

  it('sem estatísticas a fila continua inteira', async () => {
    stubApi((call) =>
      call.path === '/api/training/stats' ? json({ error: { code: 'internal_error', message: 'x' } }, 500) : undefined,
    )
    renderApp('/treino')
    expect(await screen.findByRole('progressbar', { name: 'Novos de hoje' })).toBeInTheDocument()
    await act(async () => {})
    expect(screen.queryByText(/Sequência:/)).toBeNull()
  })
})

describe('Treino: mapa em matriz', () => {
  const open = async () => {
    const calls = stubApi((call) => (call.path === '/api/training/map' ? MAP : undefined))
    renderApp('/treino?view=map')
    const region = await screen.findByRole('region', { name: 'Mapa por fase e tipo de erro' })
    return { calls, region }
  }

  it('tem uma linha por fase e uma coluna por tipo presente, com ícone', async () => {
    const { region } = await open()
    const table = within(region).getByRole('table')
    expect(within(table).getAllByRole('columnheader').map((th) => th.textContent)).toEqual(['Mate', 'Peça pendurada'])
    expect(within(table).getAllByRole('rowheader').map((th) => th.textContent)).toEqual(['Abertura', 'Meio-jogo', 'Final'])
    within(table).getAllByRole('columnheader').forEach((th) => expect(th.querySelector('svg[aria-hidden="true"]')).not.toBeNull())
    expect(region).not.toHaveAttribute('tabindex')
    expect(screen.queryByText(/Role a tabela para o lado/)).toBeNull()
  })

  it('só quando a tabela rola na horizontal a região entra no Tab e aparece a dica de rolagem', async () => {
    const width = (name: 'scrollWidth' | 'clientWidth', value: number) =>
      vi.spyOn(HTMLElement.prototype, name, 'get').mockImplementation(function (this: HTMLElement) {
        return this.classList.contains('matrix-wrap') ? value : 0
      })
    width('scrollWidth', 600)
    width('clientWidth', 300)
    const { region } = await open()
    await waitFor(() => expect(region).toHaveAttribute('tabindex', '0'))
    expect(screen.getByText('Role a tabela para o lado para ver todos os tipos de erro.')).toBeInTheDocument()
    vi.restoreAllMocks()
  })

  it('cada célula com erros é um link com nome completo, números visíveis e trilha na URL', async () => {
    const { region } = await open()
    const link = within(region).getByRole('link', { name: 'Peça pendurada · Meio-jogo: 18 erros, 4 de 18 resolvidos, 10 liberados, 3 para rever' })
    expect(link).toHaveTextContent('184/18')
    expect(link).toHaveAttribute('href', '/treino?view=map&phase=middlegame&theme=hanging')
    expect(within(region).getByRole('link', { name: 'Mate · Abertura: 4 erros, 0 de 4 resolvidos, 4 liberados' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Peça pendurada · Meio-jogo: 18 erros, 4 de 18 resolvidos, 10 liberados, 3 para rever' })).toBeInTheDocument()
    expect(screen.queryByRole('progressbar', { name: /Resolvidos:/ })).toBeNull()
  })

  it('a cor escurece com os erros e células sem trilha dizem "Sem erros" sem virar link', async () => {
    const { region } = await open()
    const cells = within(region).getAllByRole('cell')
    const hanging = cells.find((c) => c.querySelector('a')?.getAttribute('href')?.includes('hanging'))!
    const mate = cells.find((c) => c.querySelector('a')?.getAttribute('href')?.includes('theme=mate'))!
    expect(hanging.style.getPropertyValue('--level')).toBe('60%')
    expect(Number.parseInt(mate.style.getPropertyValue('--level'))).toBeLessThan(60)
    const empties = cells.filter((c) => c.classList.contains('matrix-empty'))
    expect(empties).toHaveLength(4)
    empties.forEach((c) => expect(c).toHaveTextContent('Sem erros'))
    expect(within(region).getAllByRole('link')).toHaveLength(2)
  })

  it('clicar numa célula abre a trilha', async () => {
    const calls = stubApi((call) => {
      if (call.path === '/api/training/map') return MAP
      if (call.path === '/api/puzzles') return { generation: IDLE, today: TODAY, thresholds: { inaccuracy: 5, mistake: 10, blunder: 20 }, total: 0, limit: 20, offset: 0, items: [] }
      return undefined
    })
    renderApp('/treino?view=map')
    const region = await screen.findByRole('region', { name: 'Mapa por fase e tipo de erro' })
    fireEvent.click(within(region).getByRole('link', { name: /Mate · Abertura/ }))
    await waitFor(() => expect(location).toBe('/treino?view=map&phase=opening&theme=mate'))
    await waitFor(() => expect(calls.some((c) => c.path === '/api/puzzles')).toBe(true))
  })

  it('o ícone do tema aparece em "onde você mais erra"', async () => {
    await open()
    const worst = screen.getByRole('list', { name: 'Tipos de erro mais frequentes' })
    expect(worst.querySelector('.worst-icon')).not.toBeNull()
  })
})

describe('Treino: estilo da matriz', () => {
  it('o contêiner é posicionado para o texto oculto não alargar a página em 320 px', () => {
    const css = readFileSync(`${process.cwd()}/src/styles/training.css`, 'utf8')
    expect(css).toMatch(/\.matrix-wrap\s*\{[^}]*position:\s*relative[^}]*overflow-x:\s*auto/)
  })

  it('a rolagem tem indício: sombra nas bordas e coluna da fase fixa', () => {
    const css = readFileSync(`${process.cwd()}/src/styles/training.css`, 'utf8')
    const wrap = css.match(/\.matrix-wrap \{([^}]*)\}/)![1]
    expect(wrap).toMatch(/radial-gradient\(farthest-side at 0 50%/)
    expect(wrap).toMatch(/radial-gradient\(farthest-side at 100% 50%/)
    expect(wrap).toMatch(/local/)
    const header = css.match(/\.matrix tbody th \{([^}]*)\}/)![1]
    expect(header).toMatch(/position:\s*sticky/)
    expect(header).toMatch(/left:\s*0/)
    expect(header).toMatch(/background:\s*var\(--color-surface\)/)
  })

  it('Rever e Resolver têm a mesma largura mínima', () => {
    const css = readFileSync(`${process.cwd()}/src/styles/training.css`, 'utf8')
    expect(css.match(/\.puzzle-row \.button \{([^}]*)\}/)![1]).toMatch(/min-width:\s*112px/)
  })
})
