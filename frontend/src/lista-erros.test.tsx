import { screen, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { gameDetail, gameItem, renderApp, stubGame } from './test/revisao'

vi.mock('react-chessboard', () => ({ Chessboard: () => null }))

afterEach(() => vi.unstubAllGlobals())

describe('Lista de partidas: o rótulo diz que são erros', () => {
  const list = (items = [gameItem({ errors: { inaccuracies: 1, mistakes: 2, blunders: 0 } })]) =>
    stubGame(gameDetail(), { '/api/games': { total: items.length, limit: 20, offset: 0, games: items } })

  it('o plano B diz que a contagem é simplificada (as classes definitivas contam diferente), no leitor e no title', async () => {
    list()
    renderApp('/partidas')
    const row = (await screen.findAllByRole('link', { name: /Bob/ }))[0]
    expect(within(row).getByText('Erros, contagem simplificada: 1 imprecisão, 2 erros, 0 capivaradas')).toHaveClass(
      'visually-hidden',
    )
    expect(row.querySelector('.game-analysis')).toHaveAttribute(
      'title',
      'Contagem simplificada de imprecisões, erros e capivaradas, até a contagem das classes ficar pronta',
    )
    expect(row.querySelector('.mark-count')).toHaveAttribute('title', 'Imprecisão (contagem simplificada)')
  })

  it('partida sem análise concluída não leva o título de erros', async () => {
    list([gameItem({ analysis_status: 'pending', errors: null as never })])
    renderApp('/partidas')
    const row = (await screen.findAllByRole('link', { name: /Bob/ }))[0]
    expect(row.querySelector('.game-analysis')).not.toHaveAttribute('title')
    expect(within(row).queryByText(/Erros:/)).toBeNull()
  })
})
