import { act, cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  RULES,
  THREE_MOVES,
  childPending,
  childReady,
  evals,
  json,
  pending,
  ready,
  renderTree,
  stubTreeApi,
  treeMove,
  treePosition,
  unavailable,
} from './test/arvoreMotor'

vi.mock('react-chessboard', async (importOriginal) => ({
  ...(await importOriginal<typeof import('react-chessboard')>()),
  Chessboard: () => null,
}))

afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

const meter = () => screen.getByRole('meter', { name: /Avaliação da posição/ })
const row = (name: RegExp) => within(screen.getByRole('table', { name: 'Lances jogados' })).getByRole('row', { name })
const quiet = (ms = 700) => act(() => new Promise((resolve) => setTimeout(resolve, ms)))

describe('Árvore com o motor: a barra e os melhores lances', () => {
  it('posição pronta: barra com +0,6 e a chance com uma casa, e os três melhores lances com perda', async () => {
    stubTreeApi({
      position: () => treePosition(ready(), THREE_MOVES),
      evalsFor: () => evals(ready(), [childReady('e2e4', 'e4', true, { loss: 0, source: 'parent_lines', depth: 14 })]),
    })
    renderTree()
    expect(await screen.findByRole('meter')).toHaveAttribute('aria-valuetext', expect.stringContaining('chance de vitória 55,6%'))
    expect(meter()).toHaveTextContent('+0,6')
    expect(screen.getByText('chance de vitória 55,6%')).toBeInTheDocument()

    const list = await screen.findByRole('list', { name: 'Melhores lances do motor' })
    const items = within(list).getAllByRole('listitem')
    expect(items).toHaveLength(3)
    expect(items[0]).toHaveTextContent('1. e4')
    expect(items[0]).toHaveTextContent('55,6%')
    expect(items[0]).toHaveTextContent('Melhor do motor')
    expect(items[1]).toHaveTextContent('Melhor do motor')
    expect(items[1]).toHaveTextContent('0,4 pontos abaixo do melhor')
    expect(items[2]).not.toHaveTextContent('Melhor do motor')
    expect(items[2]).toHaveTextContent('Perde 2,4 pontos em relação ao melhor')
  })

  it('de pretas, quem joga na posição é o adversário: o título e a nota dizem isso', async () => {
    stubTreeApi({
      position: () => treePosition(ready({ pov: 'black' }), THREE_MOVES, { user_to_move: false }),
      evalsFor: () => evals(ready(), []),
    })
    renderTree()
    expect(await screen.findByText(/Os melhores lances do adversário/)).toBeInTheDocument()
    expect(await screen.findByText('O adversário perde 2,4 pontos em relação ao melhor')).toBeInTheDocument()
  })

  it('a posição pendente vira pronta pelo polling, sem repetir depois de completa', async () => {
    const api = stubTreeApi({
      position: () => treePosition(pending(), THREE_MOVES),
      evalsFor: (_call, nth) =>
        nth === 1
          ? evals(pending(), THREE_MOVES.map((m) => childPending(m.uci, m.san)), false)
          : evals(ready(), [childReady('e2e4', 'e4', true), childReady('d2d4', 'd4', true), childReady('a2a3', 'a3', true)]),
    })
    renderTree()
    const bar = await screen.findByRole('status', { name: 'Avaliação da posição: calculando' })
    expect(bar).toBeInTheDocument()
    expect(await screen.findByRole('meter')).toHaveTextContent('+0,6')
    expect(await screen.findByRole('list', { name: 'Melhores lances do motor' })).toBeInTheDocument()
    expect(api.evalsCalls()).toHaveLength(2)
    await quiet(900)
    expect(api.evalsCalls()).toHaveLength(2)
  })

  it('sem motor: mostra a mensagem do back, a barra fica cinza, a coluna some e a árvore funciona', async () => {
    const api = stubTreeApi({ position: () => treePosition(unavailable(), THREE_MOVES) })
    renderTree()
    expect(await screen.findByText(/Stockfish não encontrado\. A árvore continua funcionando/)).toBeInTheDocument()
    expect(screen.getByRole('img', { name: 'Avaliação da posição: indisponível' })).toBeInTheDocument()
    expect(screen.queryByRole('columnheader', { name: /Motor/ })).toBeNull()
    expect(screen.getByRole('button', { name: '1. e4' })).toBeEnabled()
    await quiet(500)
    expect(api.evalsCalls()).toHaveLength(0)
  })

  it('xeque-mate no tabuleiro: a barra diz "xeque-mate" e o cartão não lista lances', async () => {
    const terminal = ready({ cp: null, mate: 0, win_pct: 0, terminal: 'checkmate', source: 'rules', depth: 0, best_moves: [] })
    stubTreeApi({ position: () => treePosition(terminal, []), evalsFor: () => evals(terminal, []) })
    renderTree()
    const bar = await screen.findByRole('meter')
    expect(bar).toHaveAttribute('aria-valuetext', expect.stringContaining('xeque-mate, o adversário vence'))
    expect(screen.getByText('Xeque-mate: o adversário vence')).toBeInTheDocument()
    expect(screen.getByText('Xeque-mate, o adversário vence.')).toBeInTheDocument()
    expect(screen.queryByRole('list', { name: 'Melhores lances do motor' })).toBeNull()
  })

  it('afogamento: empate, 50%', async () => {
    const stale = ready({ cp: 0, mate: null, win_pct: 50, terminal: 'stalemate', source: 'rules', depth: 0, best_moves: [] })
    stubTreeApi({ position: () => treePosition(stale, []), evalsFor: () => evals(stale, []) })
    renderTree()
    expect(await screen.findByText('Afogamento: empate')).toBeInTheDocument()
  })

  it('mate a favor "M5" e mate contra "-M3", do ponto de vista do usuário', async () => {
    const mateFor = ready({ cp: null, mate: 5, win_pct: 100 })
    stubTreeApi({ position: () => treePosition(mateFor, []), evalsFor: () => evals(mateFor, []) })
    const { unmount } = renderTree()
    expect(await screen.findByRole('meter')).toHaveTextContent('M5')
    expect(screen.getByRole('meter')).toHaveAttribute('aria-valuetext', expect.stringContaining('chance de vitória 100%'))
    unmount()

    const mateAgainst = ready({ cp: null, mate: -3, win_pct: 0 })
    stubTreeApi({ position: () => treePosition(mateAgainst, []), evalsFor: () => evals(mateAgainst, []) })
    renderTree()
    expect(await screen.findByRole('meter')).toHaveTextContent('-M3')
    expect(screen.getByRole('meter')).toHaveAttribute('aria-valuenow', '0')
  })

  it('falha no polling (500): avisa, a barra fica cinza e "Tentar de novo" pergunta outra vez', async () => {
    let fail = true
    const api = stubTreeApi({
      position: () => treePosition(pending(), THREE_MOVES),
      evalsFor: () =>
        fail
          ? json({ error: { code: 'internal_error', message: 'Erro interno.' } }, 500)
          : evals(ready(), THREE_MOVES.map((m) => childReady(m.uci, m.san, true))),
    })
    renderTree()
    expect(await screen.findByText(/O motor está demorando/)).toBeInTheDocument()
    expect(screen.getByRole('img', { name: 'Avaliação da posição: indisponível' })).toBeInTheDocument()
    fail = false
    fireEvent.click(screen.getByRole('button', { name: 'Tentar de novo' }))
    expect(await screen.findByRole('meter')).toHaveTextContent('+0,6')
    expect(api.evalsCalls()).toHaveLength(2)
  })

  it('desiste depois de 60 s sem terminar e oferece tentar de novo', async () => {
    let clock = 0
    vi.spyOn(Date, 'now').mockImplementation(() => (clock += 20_000))
    const api = stubTreeApi({
      position: () => treePosition(pending(), THREE_MOVES),
      evalsFor: () => evals(pending(), [], false),
    })
    renderTree()
    expect(await screen.findByText(/O motor está demorando/)).toBeInTheDocument()
    const calls = api.evalsCalls().length
    expect(calls).toBeLessThan(8)
    await quiet(600)
    expect(api.evalsCalls()).toHaveLength(calls)
  })
})

describe('Árvore com o motor: a coluna e o selo de cada lance', () => {
  const setup = (items: ReturnType<typeof childReady>[], rules = RULES, moves = THREE_MOVES) =>
    stubTreeApi({
      position: () => treePosition(ready({ rules }), moves),
      evalsFor: () => evals(ready({ rules }), items),
    })

  it('mostra a avaliação depois do lance e o selo "melhor do motor"', async () => {
    setup([childReady('e2e4', 'e4', true, { cp: 60, win_pct: 55.6, loss: 0, best: true })])
    renderTree()
    await waitFor(() => expect(row(/1\. e4/)).toHaveTextContent('Melhor do motor'))
    expect(row(/1\. e4/)).toHaveTextContent('+0,6')
    expect(row(/1\. e4/)).toHaveTextContent('chance de vitória 55,6%')
    expect(screen.getByRole('columnheader', { name: /Motor/ })).toBeInTheDocument()
  })

  it('"perde X pontos" a partir de rules.notable_loss; abaixo dele só a avaliação', async () => {
    setup([
      childReady('e2e4', 'e4', true, { cp: -40, win_pct: 46.3, loss: 2.3, best: false }),
      childReady('d2d4', 'd4', true, { cp: 10, win_pct: 50.9, loss: 1.9, best: false }),
    ])
    renderTree()
    await waitFor(() => expect(row(/1\. e4/)).toHaveTextContent('Perde 2,3 pontos'))
    expect(row(/1\. d4/)).toHaveTextContent('+0,1')
    expect(row(/1\. d4/)).not.toHaveTextContent('Perde')
    expect(row(/1\. d4/).querySelector('.eval-value')).toHaveAttribute('title', expect.stringContaining('1,9 pontos'))
  })

  it('o corte vem de rules, não do front: com notable_loss 3, perder 2,3 não ganha selo', async () => {
    setup([childReady('e2e4', 'e4', true, { loss: 2.3, best: false, cp: -40, win_pct: 46.3 })], { best_loss: 0.5, notable_loss: 3 })
    renderTree()
    await waitFor(() => expect(row(/1\. e4/)).toHaveTextContent('-0,4'))
    expect(row(/1\. e4/)).not.toHaveTextContent('Perde')
  })

  it('lance do adversário com perda alta é bom para você e o texto não confunde', async () => {
    stubTreeApi({
      position: () => treePosition(ready({ pov: 'white' }), [treeMove('e7e5', 'e5', 5)], { user_to_move: false }),
      evalsFor: () => evals(ready(), [childReady('e7e5', 'e5', false, { cp: 150, win_pct: 63.2, loss: 8.9, best: false })]),
    })
    renderTree('/aberturas?color=white&line=e2e4')
    await waitFor(() => expect(row(/1\.\.\. e5/)).toHaveTextContent('O adversário perde 8,9 pontos'))
    expect(row(/1\.\.\. e5/)).not.toHaveTextContent('Perde 8,9')
  })

  it('loss nulo: só a avaliação, sem selo, mesmo em lance de perda grande em outra posição', async () => {
    setup([childReady('e2e4', 'e4', true, { loss: null, best: null, cp: 20, win_pct: 52.9 })])
    renderTree()
    await waitFor(() => expect(row(/1\. e4/)).toHaveTextContent('+0,2'))
    expect(row(/1\. e4/)).not.toHaveTextContent('Melhor do motor')
    expect(row(/1\. e4/)).not.toHaveTextContent('Perde')
  })

  it('lance que dá xeque-mate: "Mate", sem número, e a chance fala por extenso', async () => {
    setup([childReady('e2e4', 'e4', true, { cp: null, mate: 0, win_pct: 100, terminal: 'checkmate', source: 'rules', depth: 0, loss: 0, best: true })])
    renderTree()
    await waitFor(() => expect(row(/1\. e4/)).toHaveTextContent('Mate'))
    expect(row(/1\. e4/)).toHaveTextContent('xeque-mate, você vence')
  })

  it('o texto para leitor de tela existe em todo lance avaliado e o selo não depende de cor', async () => {
    setup([childReady('e2e4', 'e4', true, { loss: 4.1, best: false, cp: -80, win_pct: 42.1 })])
    renderTree()
    await waitFor(() => expect(row(/1\. e4/)).toHaveTextContent('Perde 4,1 pontos'))
    expect(within(row(/1\. e4/)).getByText(/Motor, depois do lance: o adversário está melhor/)).toHaveClass('visually-hidden')
    expect(row(/1\. e4/).querySelector('.eval-seal-loss')?.textContent).toMatch(/Perde/)
  })

  it('lance sem avaliação pronta mostra "calculando" só para quem foi pedido', async () => {
    stubTreeApi({
      position: () => treePosition(ready(), THREE_MOVES),
      evalsFor: () => evals(ready(), [childPending('e2e4', 'e4')], false),
    })
    renderTree()
    await waitFor(() => expect(row(/1\. e4/)).toHaveTextContent('Calculando a avaliação do motor'))
  })
})

describe('Árvore com o motor: as requisições', () => {
  it('pede os lances na ordem da tela (jogados e, depois, a teoria), só uma vez cada, e para quando completa', async () => {
    const api = stubTreeApi({
      position: () => treePosition(ready(), THREE_MOVES),
      evalsFor: (_call, nth) =>
        nth === 1
          ? evals(ready(), [childReady('e2e4', 'e4', true), childPending('d2d4', 'd4'), childPending('a2a3', 'a3')], false)
          : evals(ready(), [childReady('d2d4', 'd4', true), childReady('a2a3', 'a3', true)]),
    })
    renderTree()
    await waitFor(() => expect(api.evalsCalls()).toHaveLength(2))
    expect(api.evalsCalls()[0].params.get('moves')).toBe('e2e4,d2d4,a2a3')
    expect(api.evalsCalls()[1].params.get('moves')).toBe('d2d4,a2a3')
    await quiet(900)
    expect(api.evalsCalls()).toHaveLength(2)
    expect(api.calls.filter((c) => c.path === '/api/openings/position').every((c) => c.params.get('eval') === 'on')).toBe(true)
  })

  it('nunca manda FEN: só line e moves em UCI, e nenhum URL tem uma posição', async () => {
    const api = stubTreeApi({
      position: () => treePosition(pending(), THREE_MOVES, { fen: 'rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1' }),
      evalsFor: () => evals(ready(), THREE_MOVES.map((m) => childReady(m.uci, m.san, true))),
    })
    renderTree('/aberturas?color=white&line=e2e4')
    await waitFor(() => expect(api.evalsCalls().length).toBeGreaterThan(0))
    for (const call of api.calls) {
      expect(call.url).not.toMatch(/fen/i)
      expect(call.url).not.toMatch(/[rnbqkpRNBQKP1-8]{1,8}\/[rnbqkpRNBQKP1-8]{1,8}\//)
    }
    expect(api.evalsCalls()[0].params.get('line')).toBe('e2e4')
    for (const call of api.evalsCalls()) {
      expect([...call.params.keys()].every((key) => ['color', 'line', 'moves'].includes(key))).toBe(true)
    }
  })

  it('para ao desmontar a tela, sem mais chamadas', async () => {
    const api = stubTreeApi({
      position: () => treePosition(pending(), THREE_MOVES),
      evalsFor: () => evals(pending(), [], false),
    })
    const { unmount } = renderTree()
    await waitFor(() => expect(api.evalsCalls().length).toBeGreaterThan(0))
    unmount()
    const calls = api.evalsCalls().length
    await quiet(1200)
    expect(api.evalsCalls()).toHaveLength(calls)
  })

  it('ao trocar de linha para de perguntar pela antiga e a resposta velha não aparece', async () => {
    const api = stubTreeApi({
      position: () => treePosition(pending(), THREE_MOVES),
      evalsFor: (call) => {
        if (call.params.get('line') === 'e2e4') {
          return evals(pending(), [], false)
        }
        return evals(ready({ win_pct: 55.6 }), [])
      },
    })
    renderTree('/aberturas?color=white&line=e2e4')
    await waitFor(() => expect(api.evalsCalls().length).toBeGreaterThan(0))
    fireEvent.click(screen.getByRole('link', { name: 'Início' }))
    await waitFor(() => expect(api.evalsCalls().some((c) => !c.params.has('line'))).toBe(true))
    const oldCalls = () => api.evalsCalls().filter((c) => c.params.get('line') === 'e2e4').length
    const before = oldCalls()
    await quiet(900)
    expect(oldCalls()).toBe(before)
    expect(await screen.findByRole('meter')).toHaveTextContent('+0,6')
  })

  it('nada de avaliação sem a tela da árvore: o ranking não chama /position nem /evals', async () => {
    const api = stubTreeApi({ position: () => treePosition(ready(), []) })
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        const url = new URL(String(input), 'http://localhost')
        api.calls.push({ path: url.pathname, params: url.searchParams, url: String(input) })
        if (url.pathname === '/api/health') return json({ status: 'ok', username: 'alice' })
        if (url.pathname === '/api/openings/ranking') return json({ color: 'white', openings: [], index: { state: 'idle', total_games: 1, pending_games: 0 } })
        throw new Error(`Unexpected request: ${input}`)
      }),
    )
    renderTree('/aberturas?color=white')
    await screen.findByText(/Nenhuma partida de brancas ainda/)
    expect(api.calls.some((c) => c.path.startsWith('/api/openings/position'))).toBe(false)
  })
})

class FakeObserver {
  static instances: FakeObserver[] = []
  callback: IntersectionObserverCallback
  targets = new Set<Element>()
  constructor(callback: IntersectionObserverCallback) {
    this.callback = callback
    FakeObserver.instances.push(this)
  }
  observe = (el: Element) => void this.targets.add(el)
  unobserve = (el: Element) => void this.targets.delete(el)
  disconnect = () => this.targets.clear()
  takeRecords = () => []
  show(ucis: string[]) {
    const entries = [...this.targets].map((target) => ({
      target,
      isIntersecting: ucis.includes((target as HTMLElement).dataset.evalUci ?? ''),
    }))
    act(() => this.callback(entries as IntersectionObserverEntry[], this as unknown as IntersectionObserver))
  }
}


describe('Árvore com o motor: só os lances visíveis', () => {
  it('depois de mudar de posição, lances da posição anterior não são pedidos', async () => {
    vi.stubGlobal('IntersectionObserver', FakeObserver)
    const api = stubTreeApi({
      position: (call) =>
        treePosition(
          ready(),
          call.params.get('line') ? [treeMove('e7e5', 'e5', 5), treeMove('c7c5', 'c5', 3)] : [treeMove('e2e4', 'e4', 5), treeMove('d2d4', 'd4', 3)],
        ),
      evalsFor: () => evals(ready(), []),
    })
    renderTree()
    await waitFor(() => expect(FakeObserver.instances.at(-1)!.targets.size).toBe(2))
    FakeObserver.instances.at(-1)!.show(['e2e4', 'd2d4'])
    await waitFor(() => expect(api.evalsCalls()).toHaveLength(1))
    expect(api.evalsCalls()[0].params.get('moves')).toBe('e2e4,d2d4')

    fireEvent.click(within(row(/1\. e4/)).getByRole('button', { name: '1. e4' }))
    await waitFor(() => expect(row(/1\.\.\. e5/)).toBeInTheDocument())
    await quiet(600)
    for (const call of api.evalsCalls().slice(1)) {
      const asked = (call.params.get('moves') ?? '').split(',').filter(Boolean)
      expect(asked.every((uci) => ['e7e5', 'c7c5'].includes(uci))).toBe(true)
    }
  })

  const MANY = Array.from({ length: 16 }, (_, i) => treeMove(`a${(i % 8) + 1}b${Math.floor(i / 8) + 1}`.replace('a', String.fromCharCode(97 + (i % 8))), `M${i}`, 20 - i))

  it('pede no máximo 12, de cima para baixo, e ao rolar pede só os novos', async () => {
    vi.stubGlobal('IntersectionObserver', FakeObserver)
    const all = MANY.map((m) => m.uci)
    const api = stubTreeApi({
      position: () => treePosition(ready(), MANY),
      evalsFor: (call) =>
        evals(
          ready(),
          (call.params.get('moves') ?? '').split(',').filter(Boolean).map((uci) => childReady(uci, MANY.find((m) => m.uci === uci)!.san, true)),
        ),
    })
    renderTree()
    await screen.findByRole('table', { name: 'Lances jogados' })
    await waitFor(() => expect(FakeObserver.instances.at(-1)!.targets.size).toBe(16))
    expect(api.evalsCalls()).toHaveLength(0)

    FakeObserver.instances.at(-1)!.show(all)
    await waitFor(() => expect(api.evalsCalls()).toHaveLength(1))
    expect(api.evalsCalls()[0].params.get('moves')!.split(',')).toEqual(all.slice(0, 12))

    FakeObserver.instances.at(-1)!.show(all.slice(8))
    await waitFor(() => expect(api.evalsCalls()).toHaveLength(2))
    expect(api.evalsCalls()[1].params.get('moves')!.split(',')).toEqual(all.slice(12, 16))
    await quiet(400)
    expect(api.evalsCalls()).toHaveLength(2)
  })
})
