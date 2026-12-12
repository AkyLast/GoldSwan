import { fireEvent, render, screen, within } from '@testing-library/react'
import { readFileSync } from 'node:fs'
import { describe, expect, it, vi } from 'vitest'
import type { Position, TreeMove } from './api/types'
import { TreeMoves } from './components/openings/TreeMoves'

const move = (overrides: Partial<TreeMove> = {}): TreeMove => ({
  uci: 'e2e4',
  san: 'e4',
  games: 135,
  wins: 72,
  draws: 3,
  losses: 60,
  score: 0.5444,
  avg_win_chance: 51.8,
  analyzed_games: 3,
  in_theory: true,
  in_repertoire: false,
  opening: { eco: 'B00', name: "King's Pawn", family: "King's Pawn" },
  ...overrides,
})

const position = (moves: TreeMove[]): Position =>
  ({ user_to_move: true, moves }) as unknown as Position

function setup(moves: TreeMove[], extra: Partial<Parameters<typeof TreeMoves>[0]> = {}) {
  const actions = { onPlay: vi.fn(), onMark: vi.fn(), onShowGames: vi.fn() }
  render(<TreeMoves position={position(moves)} ply={1} filtered={false} saving={false} {...actions} {...extra} />)
  return actions
}

const table = () => screen.getByRole('table', { name: 'Lances jogados' })

describe('Árvore de aberturas: tabela', () => {
  it('tem as colunas do plano; a coluna "Motor" só existe quando a árvore tem avaliação', () => {
    setup([move()])
    const headers = within(table()).getAllByRole('columnheader').map((th) => th.textContent)
    expect(headers).toEqual(['Lance', 'Partidas', 'Vitórias, empates e derrotas', 'Aproveitamento', 'Na base', 'Ações'])
    expect(table().querySelector('.tree-eval')).toBeNull()
  })

  it('a barra diz as três contagens por extenso e mostra os números sem depender da cor', () => {
    setup([move()])
    const row = within(table()).getByRole('row', { name: /1\. e4/ })
    expect(within(row).getByText('72 vitórias, 3 empates, 60 derrotas')).toHaveClass('visually-hidden')
    const numbers = row.querySelector('.result-numbers')!
    expect(numbers).toHaveAttribute('aria-hidden', 'true')
    expect(numbers.textContent).toBe('72 V3 E60 D')
    const widths = [...row.querySelectorAll<HTMLElement>('.result-track span')].map((s) => parseFloat(s.style.width))
    expect(widths[0]).toBeCloseTo(53.33, 1)
    expect(widths[1]).toBeCloseTo(2.22, 1)
    expect(widths[2]).toBeCloseTo(44.44, 1)
  })

  it('singular e zero: "1 vitória, 0 empates, 0 derrotas" e barra sem divisão por zero', () => {
    setup([move({ games: 1, wins: 1, draws: 0, losses: 0, score: 1 }), move({ uci: 'd2d4', san: 'd4', games: 0, wins: 0, draws: 0, losses: 0, score: null })])
    expect(screen.getByText('1 vitória, 0 empates, 0 derrotas')).toBeInTheDocument()
    expect(table().querySelectorAll('.result-track span')).toHaveLength(3)
    expect(document.querySelector('[style*="NaN"]')).toBeNull()
  })

  it('o rótulo "Aproveitamento:" aparece só no cartão do celular, escondido do leitor de tela', () => {
    setup([move()])
    const label = Array.from(table().querySelectorAll('.tree-label')).find((el) => el.textContent?.startsWith('Aproveitamento'))!
    expect(label).toHaveAttribute('aria-hidden', 'true')
    expect(label.closest('td')).toHaveClass('tree-col-score')
    expect(readFileSync(`${process.cwd()}/src/styles/openings.css`, 'utf8')).toMatch(/\.tree-label\s*\{\s*display:\s*none/)
  })

  it('mostra aproveitamento, partidas e a base de cada lance', () => {
    setup([move(), move({ uci: 'g1f3', san: 'Nf3', in_theory: false, score: null, avg_win_chance: null, analyzed_games: 0, games: 1 })])
    const rows = within(table()).getAllByRole('row').slice(1)
    expect(rows).toHaveLength(2)
    expect(within(rows[0]).getByText('54%')).toBeInTheDocument()
    expect(within(rows[0]).getByText('Na base')).toBeInTheDocument()
    expect(within(rows[0]).getByText('Chance de vitória 51,8%')).toBeInTheDocument()
    expect(within(rows[0]).getByText(/Chance média de vitória: 51,8% \(3 partidas analisadas\)/)).toHaveClass('visually-hidden')
    expect(within(rows[1]).getByText('Fora da base')).toBeInTheDocument()
    expect(within(rows[1]).getByText('—')).toBeInTheDocument()
    expect(within(rows[1]).getByText('Chance de vitória —')).toBeInTheDocument()
    expect(within(rows[1]).getByText(/nenhuma partida analisada/)).toBeInTheDocument()
    expect(within(rows[1]).getByText('1')).toBeInTheDocument()
  })

  it('o lance, Ver partidas e Marcar no repertório chamam as ações do lance certo', () => {
    const actions = setup([move(), move({ uci: 'd2d4', san: 'd4', games: 4, wins: 1, draws: 1, losses: 2 })])
    fireEvent.click(screen.getByRole('button', { name: '1. d4' }))
    expect(actions.onPlay).toHaveBeenCalledWith('d2d4')
    fireEvent.click(screen.getByRole('button', { name: 'Ver partidas com 1. e4' }))
    expect(actions.onShowGames).toHaveBeenCalledWith('e2e4')
    fireEvent.click(screen.getByRole('button', { name: 'Marcar no repertório: 1. d4' }))
    expect(actions.onMark).toHaveBeenCalledWith('d2d4')
  })

  it('lance já no repertório mostra o selo e não oferece marcar de novo; sem onMark não há Marcar', () => {
    setup([move({ in_repertoire: true })])
    expect(within(table()).getByText('No repertório')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Marcar no repertório/ })).toBeNull()
  })

  it('sem onPlay o botão do lance fica desabilitado; salvando desabilita Marcar', () => {
    setup([move()], { onPlay: undefined, saving: true })
    expect(screen.getByRole('button', { name: '1. e4' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Marcar no repertório: 1. e4' })).toBeDisabled()
  })

  it('o nome da abertura fica no title do botão do lance', () => {
    setup([move()])
    expect(screen.getByRole('button', { name: '1. e4' })).toHaveAttribute('title', "King's Pawn. Ver a posição depois deste lance")
    setup([move({ opening: null })])
    expect(screen.getAllByRole('button', { name: '1. e4' })[1]).toHaveAttribute('title', 'Ver a posição depois deste lance')
  })

  it('continuações sem partidas seguem como lista, sem barra', () => {
    setup([move(), move({ uci: 'd2d4', san: 'd4', games: 0, wins: 0, draws: 0, losses: 0, score: null })])
    const list = screen.getByRole('list', { name: 'Continuações sem partidas' })
    expect(within(list).getByRole('button', { name: '1. d4' })).toBeInTheDocument()
    expect(list.querySelector('.result-bar')).toBeNull()
  })
})

describe('Árvore de aberturas: estilo', () => {
  const css = readFileSync(`${process.cwd()}/src/styles/openings.css`, 'utf8')
  const tokens = readFileSync(`${process.cwd()}/src/styles/tokens.css`, 'utf8')

  it('cores da barra vêm de variáveis: verde, cinza e vermelho', () => {
    expect(tokens).toMatch(/--color-result-win:\s*var\(--color-primary\)/)
    expect(tokens).toMatch(/--color-result-draw:\s*var\(--color-disabled\)/)
    expect(tokens).toMatch(/--color-result-loss:\s*var\(--color-danger\)/)
    expect(css).toMatch(/\.wdl-win\s*\{\s*background:\s*var\(--color-result-win\)/)
    expect(css).toMatch(/\.wdl-loss\s*\{\s*background:\s*var\(--color-result-loss\)/)
  })

  it('a barra fica em linha fina acima do tabuleiro: ele não perde largura para uma coluna de barra', () => {
    const play = readFileSync(`${process.cwd()}/src/styles/play.css`, 'utf8')
    expect(play).toMatch(/\.board-with-eval-top\s*\{[^}]*flex-direction:\s*column/)
    expect(play).toMatch(/\.board-with-eval-top \.eval-bar-wrap\s*\{[^}]*flex-direction:\s*row/)
  })

  it('no cartão, a coluna de ações não tem largura mínima: "Ver partidas" sozinho encosta na borda', () => {
    const card = css.slice(css.indexOf('@media (max-width: 1200px)'))
    expect(card).toMatch(/\.tree-col-actions\s*\{[^}]*min-width:\s*0/)
  })

  it('até 1200 px cada linha vira cartão que quebra em linhas, com o cabeçalho só para leitor de tela', () => {
    const phone = css.slice(css.indexOf('@media (max-width: 1200px)'))
    expect(phone).toMatch(/\.tree-table tr\s*\{[^}]*display:\s*flex/)
    expect(phone).toMatch(/\.tree-table thead\s*\{[^}]*position:\s*absolute[^}]*clip-path:\s*inset\(50%\)/)
    expect(phone).toMatch(/\.tree-eval\s*\{\s*flex:\s*1 1 100%/)
    expect(css).toMatch(/\.tree-table\s*\{\s*min-width:\s*0/)
    expect(phone).toMatch(/\.tree-col-bar\s*\{\s*flex:\s*1 1 100%/)
    expect(phone).toMatch(/\.tree-col-score\s*\{[^}]*min-width:\s*0[^}]*white-space:\s*normal/)
  })
})
