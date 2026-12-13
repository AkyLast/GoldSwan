import { act, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { ClassCountsBySide, GameItem } from './api/types'
import { classChips, classesNotice, classesSpoken, gameClasses } from './gameClasses'
import { classCounts } from './summary'
import { gameDetail, gameItem, renderApp, stubGame } from './test/revisao'

vi.mock('react-chessboard', () => ({ Chessboard: () => null }))

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

const COUNTS: ClassCountsBySide = {
  brilliant: 1,
  great: 2,
  best: 14,
  excellent: 9,
  good: 5,
  inaccuracy: 2,
  missed_opportunity: 1,
  mistake: 0,
  blunder: 3,
}
const OPPONENT: ClassCountsBySide = { ...COUNTS, blunder: 0, mistake: 4 }

const withClasses = (overrides: Partial<GameItem> = {}) =>
  gameItem({ classes: { user: COUNTS, opponent: OPPONENT }, ...overrides })

const list = (games: GameItem[], index: object = { state: 'idle', pending_games: 0 }) =>
  stubGame(gameDetail(), { '/api/games': { total: games.length, limit: 20, offset: 0, games, classes_index: index } })

describe('Lista de partidas: as nove classes', () => {
  it('mostra as classes que levam marca na revisão, com os mesmos símbolos, e conta todas para leitor de tela', async () => {
    list([withClasses()])
    renderApp('/partidas')
    const row = (await screen.findAllByRole('link', { name: /Bob/ }))[0]
    const marks = [...row.querySelectorAll('.mark-count')].map((el) => el.textContent)
    expect(marks).toEqual(['1', '!2', '?!2', '1', '0', '3'])
    const glyphs = [...row.querySelectorAll('.mark-count')].map((el) => el.querySelector('img')?.getAttribute('title') ?? el.querySelector('.mark')?.textContent)
    expect(glyphs).toEqual(['Brilhante', '!', '?!', 'Oportunidade perdida', 'Erro', 'Capivarada'])
    expect(row.querySelector('.mark-seal-missed_opportunity')).not.toBeNull()
    expect(within(row).getByText(/^Seus lances: /)).toHaveClass('visually-hidden')
    expect(within(row).getByText(/^Seus lances: /)).toHaveTextContent(
      'Seus lances: 1 brilhante, 2 ótimos, 14 melhores, 9 excelentes, 5 bons, 2 imprecisões, 1 oportunidade perdida, 3 capivaradas',
    )
    expect(row.querySelector('.game-analysis')).toHaveAttribute('title', 'Seus lances por classe, como na revisão da partida')
    expect(within(row).queryByText(/Erros:/)).toBeNull()
  })

  it('plano B: sem classes (v1, contagem pendente ou sem análise) volta aos três contadores de erros', async () => {
    list([
      gameItem({ id: 1, classes: null }),
      gameItem({ id: 2, classes: undefined }),
      gameItem({ id: 3, analysis_status: 'pending', errors: null as never, classes: null }),
    ])
    renderApp('/partidas')
    const rows = await screen.findAllByRole('link', { name: /Bob/ })
    expect(rows).toHaveLength(3)
    for (const row of rows.slice(0, 2)) {
      expect(within(row).getByText(/^Erros, contagem simplificada:/)).toBeInTheDocument()
      expect(row.querySelectorAll('.mark-count')).toHaveLength(3)
    }
    expect(within(rows[2]).queryByText(/Erros, contagem simplificada|Seus lances/)).toBeNull()
    expect(within(rows[2]).getByText('Não analisada')).toBeInTheDocument()
  })

  it('partida não concluída nunca mostra classes, mesmo que o servidor mande', async () => {
    list([withClasses({ analysis_status: 'queued', errors: null as never })])
    renderApp('/partidas')
    const row = (await screen.findAllByRole('link', { name: /Bob/ }))[0]
    expect(row.querySelector('.mark-count')).toBeNull()
    expect(within(row).getByText('Na fila de análise')).toBeInTheDocument()
  })

  it('avisa discretamente quando a contagem está rodando, e não avisa em idle', async () => {
    list([withClasses(), gameItem({ id: 2, classes: null })], { state: 'running', pending_games: 3 })
    const { unmount } = renderApp('/partidas')
    const note = await screen.findByText(/Contando as classes dos lances e a precisão: 3 partidas faltam/)
    expect(note).not.toHaveAttribute('role')
    expect(note.closest('[role="status"]')).toBeNull()
    unmount()

    list([withClasses()])
    renderApp('/partidas')
    await screen.findAllByRole('link', { name: /Bob/ })
    expect(screen.queryByText(/Contando as classes/)).toBeNull()
    expect(screen.queryByText(/contagem das classes e da precisão parou/)).toBeNull()
  })

  it('failed: avisa que a contagem parou e que as outras partidas mostram só os erros', async () => {
    list([gameItem({ classes: null })], { state: 'failed', pending_games: 2 })
    renderApp('/partidas')
    expect(await screen.findByRole('alert')).toHaveTextContent('A contagem das classes e da precisão parou por erro')
  })

  it('enquanto está contando, pergunta de novo em cinco segundos e para quando termina', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    let index = { state: 'running', pending_games: 1 }
    list([gameItem({ classes: null })], index)
    const fetchSpy = globalThis.fetch as unknown as ReturnType<typeof vi.fn>
    const gamesCalls = () => fetchSpy.mock.calls.filter((call: unknown[]) => String(call[0]).startsWith('/api/games?')).length
    renderApp('/partidas')
    await screen.findByText(/Contando as classes/)
    const first = gamesCalls()
    await act(async () => {
      await vi.advanceTimersByTimeAsync(4000)
    })
    expect(gamesCalls()).toBe(first)
    index = { state: 'idle', pending_games: 0 }
    list([withClasses()], index)
    await act(async () => {
      await vi.advanceTimersByTimeAsync(2000)
    })
    await screen.findByText(/^Seus lances: /)
    expect(screen.queryByText(/Contando as classes/)).toBeNull()
    const spy = globalThis.fetch as unknown as ReturnType<typeof vi.fn>
    const after = spy.mock.calls.filter((call: unknown[]) => String(call[0]).startsWith('/api/games?')).length
    await act(async () => {
      await vi.advanceTimersByTimeAsync(12_000)
    })
    expect(spy.mock.calls.filter((call: unknown[]) => String(call[0]).startsWith('/api/games?')).length).toBe(after)
  })
})

describe('Lista de partidas: o refresh de fundo', () => {
  const gamesUrl = (call: unknown[]) => String(call[0]).startsWith('/api/games?')

  it('uma falha no refresh de 5 s não apaga a lista: avisa e tenta de novo no ciclo seguinte', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    let fail = false
    const row = withClasses()
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        const url = new URL(String(input), 'http://localhost')
        if (url.pathname === '/api/health') return new Response(JSON.stringify({ status: 'ok', username: 'alice' }), { status: 200 })
        if (url.pathname === '/api/stats/openings') return new Response(JSON.stringify({ openings: [] }), { status: 200 })
        if (url.pathname === '/api/games') {
          if (fail) return new Response(JSON.stringify({ error: { code: 'internal_error', message: 'falha' } }), { status: 500 })
          return new Response(
            JSON.stringify({ total: 1, limit: 20, offset: 0, games: [row], classes_index: { state: 'running', pending_games: 2 } }),
            { status: 200 },
          )
        }
        throw new Error(`Unexpected request: ${url}`)
      }),
    )
    const spy = globalThis.fetch as unknown as ReturnType<typeof vi.fn>
    renderApp('/partidas')
    await screen.findByText(/Contando as classes dos lances e a precisão: 2 partidas faltam/)
    const first = spy.mock.calls.filter(gamesUrl).length

    fail = true
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5_500)
    })
    expect(await screen.findByText(/Não foi possível atualizar a contagem agora/)).toBeInTheDocument()
    expect(screen.getAllByRole('link', { name: /Bob/ })).toHaveLength(1)
    expect(screen.queryByText('Não foi possível carregar as partidas')).toBeNull()
    expect(spy.mock.calls.filter(gamesUrl).length).toBe(first + 1)

    fail = false
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5_500)
    })
    await waitFor(() => expect(spy.mock.calls.filter(gamesUrl).length).toBe(first + 2))
    await waitFor(() => expect(screen.queryByText(/Não foi possível atualizar a contagem/)).toBeNull())
  })

  it('a primeira carga que falha continua mostrando o erro de sempre, sem lista', async () => {
    stubGame(gameDetail(), {})
    renderApp('/partidas')
    expect(await screen.findByText('Não foi possível carregar as partidas')).toBeInTheDocument()
  })

  it('uma lista que já nasce concluída não anuncia "terminou": a região fica vazia', async () => {
    list([withClasses()])
    renderApp('/partidas')
    await screen.findAllByRole('link', { name: /Bob/ })
    expect(document.querySelector('[role="status"].visually-hidden')!.textContent).toBe('')
  })

  it('o leitor de tela ouve só a mudança de estado, não o número que muda a cada consulta', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    let pending = 5
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        const url = new URL(String(input), 'http://localhost')
        if (url.pathname === '/api/health') return new Response(JSON.stringify({ status: 'ok', username: 'alice' }), { status: 200 })
        if (url.pathname === '/api/stats/openings') return new Response(JSON.stringify({ openings: [] }), { status: 200 })
        if (url.pathname !== '/api/games') return new Response(JSON.stringify({}), { status: 404 })
        const index = { state: pending > 0 ? 'running' : 'idle', pending_games: pending }
        pending = Math.max(0, pending - 2)
        return new Response(JSON.stringify({ total: 1, limit: 20, offset: 0, games: [gameItem({ classes: null })], classes_index: index }), { status: 200 })
      }),
    )
    renderApp('/partidas')
    await screen.findByText(/5 partidas faltam/)
    const region = () => document.querySelector('[role="status"].visually-hidden')!.textContent
    await waitFor(() => expect(region()).toBe('Contando as classes dos lances e a precisão.'))
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5_500)
    })
    await screen.findByText(/3 partidas faltam/)
    await waitFor(() => expect(region()).toBe('Contando as classes dos lances e a precisão.'))
    await act(async () => {
      await vi.advanceTimersByTimeAsync(11_000)
    })
    await waitFor(() => expect(screen.queryByText(/Contando as classes dos lances e a precisão:/)).toBeNull())
    await waitFor(() => expect(region()).toBe('A contagem das classes e da precisão terminou.'))
  })
})

describe('gameClasses: o vocabulário é o da revisão', () => {
  it('só usa as classes de partida concluída e que o servidor trouxe', () => {
    expect(gameClasses({ analysis_status: 'done', classes: { user: COUNTS, opponent: OPPONENT } })).toBe(COUNTS)
    expect(gameClasses({ analysis_status: 'done', classes: null })).toBeNull()
    expect(gameClasses({ analysis_status: 'failed', classes: { user: COUNTS, opponent: OPPONENT } })).toBeNull()
  })

  it('a lista e o detalhe dizem os mesmos números: classes da lista = review.counts do detalhe', () => {
    const listItem = withClasses()
    const detail = gameDetail({
      game: listItem,
      review: { available: true, counts: { user: COUNTS, opponent: OPPONENT } },
      class_rules: { order: Object.keys(COUNTS) },
    })
    const fromDetail = classCounts(detail)
    const fromList = classChips(gameClasses(listItem)!)
    for (const chip of fromList) {
      const row = fromDetail.rows.find((r) => r.id === chip.id)!
      expect(chip.count).toBe(row.you)
    }
    expect(fromList.map((c) => c.id)).toEqual(['brilliant', 'great', 'inaccuracy', 'missed_opportunity', 'mistake', 'blunder'])
    // O detalhe lê review.counts, a lista lê classes: a mesma partida diz os mesmos números nos dois.
    for (const id of Object.keys(COUNTS) as (keyof ClassCountsBySide)[]) {
      expect(fromDetail.rows.find((r) => r.id === id)?.you).toBe(COUNTS[id])
    }
    expect(fromList.reduce((sum, chip) => sum + chip.count, 0)).toBe(
      fromDetail.rows.filter((r) => fromList.some((c) => c.id === r.id)).reduce((sum, r) => sum + r.you, 0),
    )
  })

  it('classesSpoken ignora classes sem lance e usa o singular', () => {
    expect(classesSpoken({ best: 1, blunder: 1, good: 0 })).toBe('1 melhor, 1 capivarada')
    expect(classesSpoken({})).toBe('')
  })

  it('classesNotice só fala de running e failed', () => {
    expect(classesNotice(undefined)).toBeNull()
    expect(classesNotice({ state: 'idle', pending_games: 0 })).toBeNull()
    expect(classesNotice({ state: 'running', pending_games: 1 })?.text).toContain('1 partida falta')
    expect(classesNotice({ state: 'running', pending_games: 0 })?.kind).toBe('running')
    expect(classesNotice({ state: 'failed', pending_games: 4 })?.kind).toBe('failed')
  })
})
