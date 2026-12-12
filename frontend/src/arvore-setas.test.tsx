import { cleanup, fireEvent, screen, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { Chessboard } from 'react-chessboard'
import { best, evals, ready, renderTree, stubTreeApi, treeMove, treePosition, unavailable } from './test/arvoreMotor'
import { engineMoveList, mostPlayed, treeArrowLegend, treeArrows } from './treeArrows'

vi.mock('react-chessboard', () => {
  const calls: any[] = []
  function ChessboardMock(props: any) {
    calls.push(props.options)
    return null
  }
  ;(ChessboardMock as any).calls = calls
  return { Chessboard: ChessboardMock }
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  window.localStorage.clear()
})

const lastArrows = () => (((Chessboard as any).calls as any[]).at(-1).arrows as { startSquare: string; endSquare: string; color: string }[])
const squares = () => lastArrows().map((arrow) => `${arrow.startSquare}${arrow.endSquare}`)

const MOVES = [
  treeMove('e2e4', 'e4', 9),
  treeMove('d2d4', 'd4', 6),
  treeMove('g1f3', 'Nf3', 4),
  treeMove('c2c4', 'c4', 2),
  treeMove('a2a3', 'a3', 0),
]
const ENGINE = ready({
  best_moves: [best(1, 'b1c3', 'Nc3', 55.6, 0), best(2, 'g2g3', 'g3', 55.1, 0.4), best(3, 'h2h3', 'h3', 53.2, 2.4)],
})

function stubWith(position = ENGINE) {
  stubTreeApi({ position: () => treePosition(position, MOVES), evalsFor: () => evals(position, []) })
}

describe('Árvore: setas dos lances da posição', () => {
  it('desenha até 3 setas verdes do motor e até 3 azuis dos lances mais jogados', async () => {
    stubWith()
    renderTree()
    await screen.findByRole('list', { name: 'Melhores lances do motor' })
    expect(squares()).toEqual(['b1c3', 'g2g3', 'h2h3', 'e2e4', 'd2d4', 'g1f3'])
    expect(lastArrows().map((arrow) => arrow.color)).toEqual([
      'var(--color-arrow-best)',
      'var(--color-arrow-best)',
      'var(--color-arrow-best)',
      'var(--color-arrow-played)',
      'var(--color-arrow-played)',
      'var(--color-arrow-played)',
    ])
  })

  it('a legenda diz o que cada cor é e o texto do tabuleiro descreve cada seta', async () => {
    stubWith()
    renderTree()
    await screen.findByRole('list', { name: 'Melhores lances do motor' })
    expect(screen.getByText('Motor: Nc3, g3, h3 · Mais jogados: e4, d4, Nf3')).toBeInTheDocument()
    expect(document.querySelectorAll('.board-legend .arrow-swatch-engine, .board-legend .arrow-swatch-played')).toHaveLength(2)
    const board = screen.getByRole('group', { name: /Seta verde de melhor lance do motor para você, Nc3: de b1 para c3\./ })
    expect(board).toHaveAccessibleName(/Seta azul de lance que você mais jogou, e4: de e2 para e4\./)
  })

  it.each([
    { color: 'white', line: '', userToMove: true },
    { color: 'white', line: 'e2e4', userToMove: false },
    { color: 'black', line: '', userToMove: false },
    { color: 'black', line: 'e2e4', userToMove: true },
  ])('de $color, linha "$line": o texto diz de quem é cada seta', async ({ color, line, userToMove }) => {
    stubTreeApi({
      position: () => treePosition(ENGINE, MOVES, { color: color as 'white' | 'black', user_to_move: userToMove }),
      evalsFor: () => evals(ENGINE, []),
    })
    renderTree(`/aberturas?color=${color}&line=${line}`)
    await screen.findByRole('list', { name: 'Melhores lances do motor' })
    const board = document.querySelector('.board')!
    const name = board.getAttribute('aria-label')!
    if (userToMove) {
      expect(name).toContain('melhor lance do motor para você, Nc3')
      expect(name).toContain('lance que você mais jogou, e4')
      expect(name).not.toContain('adversário')
      expect(screen.getByText('Motor: Nc3, g3, h3 · Mais jogados: e4, d4, Nf3')).toBeInTheDocument()
    } else {
      expect(name).toContain('melhor lance do motor para o adversário, Nc3')
      expect(name).toContain('lance mais jogado pelo adversário, e4')
      expect(name).not.toContain('você mais jogou')
      expect(name).not.toContain('para você')
      expect(screen.getByText('Motor: Nc3, g3, h3 · Mais jogados pelo adversário: e4, d4, Nf3')).toBeInTheDocument()
    }
  })

  it('"Mostrar setas" liga e desliga as setas, a legenda e o texto, e fica salvo', async () => {
    stubWith()
    const view = renderTree()
    await screen.findByRole('list', { name: 'Melhores lances do motor' })
    const toggle = screen.getByRole('checkbox', { name: 'Mostrar setas' })
    expect(toggle).toBeChecked()
    fireEvent.click(toggle)
    expect(toggle).not.toBeChecked()
    expect(lastArrows()).toEqual([])
    expect(document.querySelector('.board-legend')).toBeNull()
    expect(screen.getByRole('group', { name: /Posição inicial/ })).not.toHaveAccessibleName(/Seta/)
    expect(window.localStorage.getItem('treinador.setas')).toBe('off')
    view.unmount()
    stubWith()
    renderTree()
    await screen.findByRole('list', { name: 'Melhores lances do motor' })
    expect(screen.getByRole('checkbox', { name: 'Mostrar setas' })).not.toBeChecked()
    expect(lastArrows()).toEqual([])
    fireEvent.click(screen.getByRole('checkbox', { name: 'Mostrar setas' }))
    expect(squares()).toHaveLength(6)
    expect(window.localStorage.getItem('treinador.setas')).toBe('on')
  })

  it('sem motor: só as setas dos lances jogados', async () => {
    stubWith(unavailable() as never)
    renderTree()
    await screen.findByText(/Stockfish não encontrado/)
    expect(squares()).toEqual(['e2e4', 'd2d4', 'g1f3'])
    expect(screen.getByText('Mais jogados: e4, d4, Nf3')).toBeInTheDocument()
  })

  it('um lance que é do motor e dos mais jogados tem uma seta só, a verde', async () => {
    stubWith(ready({ best_moves: [best(1, 'e2e4', 'e4', 55.6, 0)] }))
    renderTree()
    await screen.findByRole('list', { name: 'Melhores lances do motor' })
    expect(squares()).toEqual(['e2e4', 'd2d4', 'g1f3'])
    expect(lastArrows()[0].color).toBe('var(--color-arrow-best)')
    expect(lastArrows()[1].color).toBe('var(--color-arrow-played)')
  })

  it('focar ou passar o mouse num lance da tabela destaca a seta dele e esmaece as outras', async () => {
    stubWith()
    renderTree()
    await screen.findByRole('list', { name: 'Melhores lances do motor' })
    const row = within(screen.getByRole('table', { name: 'Lances jogados' })).getByRole('row', { name: /1\. d4/ })
    fireEvent.focus(within(row).getByRole('button', { name: '1. d4' }))
    const dimmed = lastArrows().filter((arrow) => arrow.color.startsWith('color-mix'))
    expect(lastArrows()).toHaveLength(6)
    expect(dimmed).toHaveLength(5)
    expect(lastArrows().find((arrow) => !arrow.color.startsWith('color-mix'))).toMatchObject({ startSquare: 'd2', endSquare: 'd4' })
    fireEvent.blur(within(row).getByRole('button', { name: '1. d4' }))
    expect(lastArrows().some((arrow) => arrow.color.startsWith('color-mix'))).toBe(false)
  })

  it('focar um lance do cartão do motor destaca a seta dele', async () => {
    stubWith()
    renderTree()
    const list = await screen.findByRole('list', { name: 'Melhores lances do motor' })
    fireEvent.mouseEnter(within(list).getAllByRole('listitem')[1])
    expect(lastArrows().find((arrow) => !arrow.color.startsWith('color-mix'))).toMatchObject({ startSquare: 'g2', endSquare: 'g3' })
    fireEvent.mouseLeave(within(list).getAllByRole('listitem')[1])
    expect(lastArrows().some((arrow) => arrow.color.startsWith('color-mix'))).toBe(false)
  })
})

describe('treeArrows', () => {
  it('limita a 3 de cada tipo e ordena os mais jogados por partidas', () => {
    const played = mostPlayed([treeMove('a2a3', 'a3', 1), treeMove('b2b3', 'b3', 7), treeMove('c2c3', 'c3', 7), treeMove('d2d3', 'd3', 0), treeMove('e2e3', 'e3', 3)])
    expect(played.map((move) => move.uci)).toEqual(['b2b3', 'c2c3', 'e2e3'])
    expect(engineMoveList(ENGINE)).toHaveLength(3)
    expect(engineMoveList(unavailable())).toEqual([])
    expect(engineMoveList(ready({ terminal: 'checkmate', best_moves: [] }))).toEqual([])
  })

  it('foco em lance sem seta não esmaece nada; a legenda só nomeia o que existe', () => {
    const set = treeArrows([{ uci: 'e2e4', san: 'e4' }], [{ uci: 'e2e4', san: 'e4' }, { uci: 'd2d4', san: 'd4' }], 'a2a3', true)
    expect(set.arrows.every((arrow) => !arrow.dimmed)).toBe(true)
    expect(treeArrowLegend(set, true).map((group) => group.text)).toEqual(['Motor: e4', 'Mais jogados: d4'])
    expect(treeArrowLegend({ engineSans: [], playedSans: ['c5'] }, false).map((group) => group.text)).toEqual(['Mais jogados pelo adversário: c5'])
    expect(treeArrowLegend({ engineSans: [], playedSans: [] }, true)).toEqual([])
  })
})
