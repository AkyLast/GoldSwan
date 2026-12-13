import { act, screen, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { GameItem } from './api/types'
import { gameDetail, gameItem, renderApp, stubGame } from './test/revisao'

vi.mock('react-chessboard', () => ({ Chessboard: () => null }))

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

const list = (games: GameItem[], index: object = { state: 'idle', pending_games: 0 }) =>
  stubGame(gameDetail(), { '/api/games': { total: games.length, limit: 20, offset: 0, games, classes_index: index } })

const rows = () => screen.findAllByRole('link', { name: /Bob/ })
const visible = (row: HTMLElement) => row.querySelector('.game-precision-line')
const gamesCalls = () =>
  (globalThis.fetch as unknown as ReturnType<typeof vi.fn>).mock.calls.filter((call: unknown[]) =>
    String(call[0]).startsWith('/api/games?'),
  ).length

describe('Lista de partidas: precisão', () => {
  it('mostra a do usuário e a do adversário com uma casa, e por extenso para leitor de tela', async () => {
    list([gameItem({ accuracy: { user: 91.14, opponent: 79 } })])
    renderApp('/partidas')
    const [row] = await rows()
    expect(visible(row)).toHaveTextContent('Precisãovocê 91,1%adversário 79,0%')
    expect(visible(row)).toHaveAttribute('aria-hidden', 'true')
    expect(within(row).getByText(/^Sua precisão/)).toHaveClass('visually-hidden')
    expect(within(row).getByText(/^Sua precisão/)).toHaveTextContent(
      'Sua precisão: 91,1 por cento. Precisão do adversário: 79,0 por cento.',
    )
    expect(row.querySelector('.game-analysis')).not.toContainElement(visible(row) as HTMLElement)
  })

  it('um lado sem lances mostra só o outro; os dois nulos não mostram nada', async () => {
    list([
      gameItem({ id: 1, accuracy: { user: null, opponent: 55.5 } }),
      gameItem({ id: 2, accuracy: { user: null, opponent: null } }),
    ])
    renderApp('/partidas')
    const [one, none] = await rows()
    expect(visible(one)).toHaveTextContent('Precisãoadversário 55,5%')
    expect(one).not.toHaveTextContent('você')
    expect(one).not.toHaveTextContent('Sua precisão')
    expect(none.querySelector('.game-precision')).toBeNull()
  })

  it('partida de análise rápida (v1) mostra a precisão junto da contagem simplificada', async () => {
    list([gameItem({ classes: null, accuracy: { user: 64.2, opponent: 70 } })])
    renderApp('/partidas')
    const [row] = await rows()
    expect(visible(row)).toHaveTextContent('você 64,2%')
    expect(within(row).getByText(/^Erros, contagem simplificada:/)).toBeInTheDocument()
  })

  it('partida não concluída não mostra precisão, mesmo que o servidor mande', async () => {
    list([
      gameItem({ id: 1, analysis_status: 'pending', errors: null, accuracy: null }),
      gameItem({ id: 2, analysis_status: 'queued', errors: null, accuracy: { user: 90, opponent: 80 } }),
      gameItem({ id: 3, analysis_status: 'failed', errors: null, accuracy: null }),
    ])
    renderApp('/partidas')
    for (const row of await rows()) {
      expect(row.querySelector('.game-precision')).toBeNull()
      expect(row).not.toHaveTextContent(/precisão/i)
    }
  })

  it('servidor sem o campo: a linha fica como era', async () => {
    list([gameItem()])
    renderApp('/partidas')
    const [row] = await rows()
    expect(row.querySelector('.game-precision')).toBeNull()
  })

  it('running: traço no lugar do número, aviso fala de precisão e a lista é pedida de novo', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    list([gameItem({ accuracy: null })], { state: 'running', pending_games: 1 })
    renderApp('/partidas')
    expect(await screen.findByText(/Contando as classes dos lances e a precisão: 1 partida falta/)).toBeInTheDocument()
    const [row] = await rows()
    expect(visible(row)).toHaveTextContent('Precisão—')
    expect(within(row).getByText('Precisão indisponível.')).toHaveClass('visually-hidden')
    expect(row).not.toHaveTextContent('%')
    const first = gamesCalls()

    list([gameItem({ accuracy: { user: 88, opponent: 77 } })])
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5_500)
    })
    await screen.findByText(/^Sua precisão: 88,0 por cento/)
    expect(screen.queryByText(/Contando as classes/)).toBeNull()
    expect(first).toBeGreaterThan(0)
  })

  it('failed: avisa, mantém o traço e não repete a consulta', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    list([gameItem({ accuracy: null })], { state: 'failed', pending_games: 1 })
    renderApp('/partidas')
    expect(await screen.findByRole('alert')).toHaveTextContent('A contagem das classes e da precisão parou por erro')
    const [row] = await rows()
    expect(visible(row)).toHaveTextContent('Precisão—')
    const first = gamesCalls()
    await act(async () => {
      await vi.advanceTimersByTimeAsync(16_000)
    })
    expect(gamesCalls()).toBe(first)
  })
})
