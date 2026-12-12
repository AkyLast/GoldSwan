import { readFileSync } from 'node:fs'
import { fireEvent, screen, within } from '@testing-library/react'
import { Chess } from 'chess.js'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { Chessboard } from 'react-chessboard'
import type { Classification, GameMove } from './api/types'
import { gameDetail, gameMove, renderApp, stubGame } from './test/revisao'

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
  vi.unstubAllGlobals()
  window.localStorage.clear()
})

const shownPosition = () => ((Chessboard as any).calls as any[]).at(-1).position as string
const shownArrows = () => ((Chessboard as any).calls as any[]).at(-1).arrows as unknown[]
const boardOptions = () => ((Chessboard as any).calls as any[]).at(-1)
const bar = () => screen.getByRole('meter', { name: /Avaliação da posição/ })

const SAN_LINE = ['e4', 'e5', 'Nf3', 'Nc6', 'Bc4', 'Bc5', 'c3', 'Nf6', 'd4', 'exd4', 'cxd4', 'Bb4+']
const CLASS_BY_PLY: Record<number, Classification> = { 3: 'mistake', 4: 'blunder', 7: 'inaccuracy', 8: 'mistake', 11: 'blunder' }

function playedLine(): GameMove[] {
  const chess = new Chess()
  return SAN_LINE.map((san, index) => {
    const before = chess.fen()
    const played = chess.move(san)
    const ply = index + 1
    return gameMove({
      ply,
      san,
      uci: `${played.from}${played.to}`,
      by_user: ply % 2 === 1,
      fen_before: before,
      fen_after: chess.fen(),
      classification: CLASS_BY_PLY[ply] ?? null,
      best: { san: 'Nc3', uci: 'b1c3' },
      eval_before: { cp: ply * 10, mate: null },
      eval_after: { cp: ply * 10 + 5, mate: null },
      win_chance_before: 40 + ply,
      win_chance_after: 41 + ply,
    })
  })
}

const moves = playedLine()
const lastPly = moves.length
const startFen = moves[0].fen_before
const afterFen = (ply: number) => (ply === 0 ? startFen : moves[ply - 1].fen_after)
const strip = () => screen.getByRole('list', { name: 'Faixa de lances' })
const currentChip = () => within(strip()).getByRole('button', { current: 'step' })
const currentPly = () => moves.findIndex((m) => currentChip().getAttribute('aria-label')?.includes(`: ${m.san}`) && currentChip().getAttribute('aria-label')?.startsWith(`Lance ${m.move_number} ${m.color === 'white' ? 'das brancas' : 'das pretas'}`)) + 1
const press = (key: string, shiftKey = false) => fireEvent.keyDown(document.body, { key, shiftKey })
const chipOf = (ply: number) => within(strip()).getAllByRole('button')[ply - 1]

async function open(ply = 0) {
  stubGame(gameDetail({ moves }))
  renderApp(ply ? `/partidas/1?ply=${ply}` : '/partidas/1')
  await screen.findByRole('list', { name: 'Faixa de lances' })
}

describe('Revisão: um lance por vez, sempre a posição depois do lance', () => {
  it('"Próximo lance" percorre todos os lances, misturando classificados e sem classe', async () => {
    await open()
    expect(shownPosition()).toBe(startFen)
    for (let ply = 1; ply <= lastPly; ply++) {
      fireEvent.click(screen.getByRole('button', { name: 'Próximo lance' }))
      expect(currentPly()).toBe(ply)
      expect(shownPosition()).toBe(afterFen(ply))
      expect(screen.getAllByText(new RegExp(`Posição depois de ${moves[ply - 1].move_number}`))[0]).toBeInTheDocument()
      expect(bar()).toHaveAttribute('aria-valuenow', String(moves[ply - 1].by_user ? 41 + ply : 100 - (41 + ply)))
    }
  })

  it('a peça anima em 250 ms a cada passo, e não anima com movimento reduzido', async () => {
    await open(1)
    fireEvent.click(screen.getByRole('button', { name: 'Próximo lance' }))
    expect(boardOptions()).toMatchObject({ showAnimations: true, animationDurationInMs: 350 })
    expect(document.querySelector<HTMLElement>('.board')!.style.getPropertyValue('--piece-move')).toBe('250ms')
    const css = readFileSync(`${process.cwd()}/src/styles/games.css`, 'utf8')
    expect(css).toMatch(/\.board \[data-piece\]\[style\*='transition'\]\s*\{\s*transition-duration:\s*var\(--piece-move\) !important/)
    vi.stubGlobal('matchMedia', (query: string) => ({ matches: query.includes('reduced-motion'), media: query, addEventListener() {}, removeEventListener() {} }))
    fireEvent.click(screen.getByRole('button', { name: 'Próximo lance' }))
    expect(boardOptions().showAnimations).toBe(false)
  })

  it('"Lance anterior" volta um lance por vez até a posição inicial', async () => {
    await open(lastPly)
    for (let ply = lastPly - 1; ply >= 0; ply--) {
      fireEvent.click(screen.getByRole('button', { name: 'Lance anterior' }))
      expect(shownPosition()).toBe(afterFen(ply))
      if (ply > 0) expect(currentPly()).toBe(ply)
    }
  })

  it('as setas do teclado mudam exatamente um lance, nos dois sentidos', async () => {
    await open()
    await screen.findByText(/Teclado:/)
    for (let ply = 1; ply <= lastPly; ply++) {
      press('ArrowRight')
      expect(shownPosition()).toBe(afterFen(ply))
    }
    for (let ply = lastPly - 1; ply >= 1; ply--) {
      press('ArrowLeft')
      expect(shownPosition()).toBe(afterFen(ply))
    }
  })

  it('clicar na faixa, Primeiro e Último mostram a posição depois do lance escolhido', async () => {
    await open()
    for (const ply of [4, 3, 8, 7, 11, 2, 5]) {
      fireEvent.click(chipOf(ply))
      expect(shownPosition()).toBe(afterFen(ply))
    }
    fireEvent.click(screen.getByRole('button', { name: 'Último lance' }))
    expect(shownPosition()).toBe(afterFen(lastPly))
    fireEvent.click(screen.getByRole('button', { name: 'Primeiro lance' }))
    expect(shownPosition()).toBe(startFen)
  })

  it('cartão do lance, faixa e barra acompanham o mesmo lance', async () => {
    await open(3)
    const card = screen.getByRole('heading', { name: 'Lance atual' }).closest('section, div.card') as HTMLElement
    expect(within(card).getByText('2. Nf3')).toBeInTheDocument()
    expect(currentChip()).toHaveTextContent('Nf3')
    expect(within(card).getByText('Avaliação do motor depois do lance, do seu ponto de vista:').parentElement).toHaveTextContent('+0,4')
    fireEvent.click(screen.getByRole('button', { name: 'Próximo lance' }))
    expect(within(card).getByText('2... Nc6')).toBeInTheDocument()
    expect(currentChip()).toHaveTextContent('Nc6')
  })
})

describe('Revisão: o selo da classe só aparece quando a peça chega', () => {
  const badge = () => document.querySelector<HTMLElement>('.board-badge')!
  const hidingRule = () => {
    const css = readFileSync(`${process.cwd()}/src/styles/games.css`, 'utf8')
    const rule = css.match(/(\.board:has\([^\n]*\.board-badge-arriving)\s*\{\s*visibility:\s*hidden;\s*\}/)
    expect(rule).not.toBeNull()
    return rule![1]
  }
  const movePiece = () => {
    const piece = document.createElement('div')
    piece.dataset.piece = 'wN'
    piece.style.transition = 'transform 350ms'
    badge().closest('.board')!.appendChild(piece)
    return piece
  }

  it('depois do lance fica escondido enquanto há peça se movendo e aparece quando ela assenta', async () => {
    await open(3)
    expect(badge()).toHaveClass('board-badge-arriving')
    expect(badge().matches(hidingRule())).toBe(false)
    const piece = movePiece()
    expect(badge().matches(hidingRule())).toBe(true)
    piece.removeAttribute('style')
    expect(badge().matches(hidingRule())).toBe(false)
  })

  it('na vista de antes do lance o selo não espera a peça', async () => {
    await open(3)
    fireEvent.click(screen.getByRole('button', { name: 'Ver o melhor lance' }))
    expect(badge()).not.toHaveClass('board-badge-arriving')
    movePiece()
    expect(badge().matches(hidingRule())).toBe(false)
  })
})

describe('Revisão: "ver antes do lance" só por pedido e só para aquele lance', () => {
  it('"Ver o melhor lance" mostra a posição de antes com as setas; navegar volta ao padrão', async () => {
    await open(4)
    expect(shownPosition()).toBe(afterFen(4))
    expect(shownArrows()).toEqual([])
    fireEvent.click(screen.getByRole('button', { name: 'Ver o melhor lance' }))
    expect(shownPosition()).toBe(moves[3].fen_before)
    expect(shownArrows()).toHaveLength(2)
    expect(screen.getAllByText(/Posição antes de 2\.\.\. Nc6/).length).toBeGreaterThan(0)
    fireEvent.click(screen.getByRole('button', { name: 'Próximo lance' }))
    expect(shownPosition()).toBe(afterFen(5))
    expect(shownArrows()).toEqual([])
    fireEvent.click(screen.getByRole('button', { name: 'Lance anterior' }))
    expect(shownPosition()).toBe(afterFen(4))
    expect(shownArrows()).toEqual([])
  })

  it('voltar ao mesmo lance por outro caminho também abre na posição de depois', async () => {
    await open(3)
    fireEvent.click(screen.getByRole('button', { name: 'Ver o melhor lance' }))
    expect(shownPosition()).toBe(moves[2].fen_before)
    fireEvent.click(chipOf(6))
    fireEvent.click(chipOf(3))
    expect(shownPosition()).toBe(afterFen(3))
  })

  it('"Ver depois do lance" desfaz o pedido e o botão de antes volta a aparecer', async () => {
    await open(2)
    expect(screen.queryByRole('button', { name: 'Ver o melhor lance' })).not.toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Ver o melhor lance' }))
    fireEvent.click(screen.getByRole('button', { name: 'Ver depois do lance' }))
    expect(shownPosition()).toBe(afterFen(2))
  })

  it('"Meu erro anterior" e "Meu próximo erro" vão ao lance e mostram a posição de depois', async () => {
    await open(1)
    fireEvent.click(screen.getByRole('button', { name: 'Ver o melhor lance' }))
    expect(shownPosition()).toBe(startFen)
    fireEvent.click(screen.getByRole('button', { name: 'Meu próximo erro' }))
    expect(currentPly()).toBe(3)
    expect(shownPosition()).toBe(afterFen(3))
    fireEvent.click(screen.getByRole('button', { name: 'Meu próximo erro' }))
    expect(currentPly()).toBe(7)
    expect(shownPosition()).toBe(afterFen(7))
    fireEvent.click(screen.getByRole('button', { name: 'Meu erro anterior' }))
    expect(currentPly()).toBe(3)
    expect(shownPosition()).toBe(afterFen(3))
  })

  it('lance que já foi o melhor não tem "Ver o melhor lance"; "Ver antes do lance" mostra a posição de antes', async () => {
    const played = moves.map((m) => (m.ply === 2 ? { ...m, best: { san: m.san, uci: m.uci } } : m))
    stubGame(gameDetail({ moves: played }))
    renderApp('/partidas/1?ply=2')
    await screen.findByRole('list', { name: 'Faixa de lances' })
    expect(screen.queryByRole('button', { name: 'Ver o melhor lance' })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Ver antes do lance' }))
    expect(shownPosition()).toBe(moves[1].fen_before)
    expect(shownArrows()).toEqual([])
    fireEvent.click(screen.getByRole('button', { name: 'Ver depois do lance' }))
    expect(shownPosition()).toBe(afterFen(2))
  })

  it('a barra segue a vista: eval_after por padrão e eval_before depois do pedido', async () => {
    await open(4)
    expect(bar()).toHaveAttribute('aria-valuenow', String(100 - 45))
    fireEvent.click(screen.getByRole('button', { name: 'Ver o melhor lance' }))
    expect(bar()).toHaveAttribute('aria-valuenow', String(100 - 44))
  })
})

describe('Revisão: interruptor "Mostrar setas"', () => {
  it('desligado, a vista "antes" não desenha setas nem legenda, e a escolha fica salva', async () => {
    await open(4)
    fireEvent.click(screen.getByRole('button', { name: 'Ver o melhor lance' }))
    expect(shownArrows()).toHaveLength(2)
    fireEvent.click(screen.getByRole('checkbox', { name: 'Mostrar setas' }))
    expect(shownArrows()).toEqual([])
    expect(document.querySelector('.board-legend')).toBeNull()
    expect(window.localStorage.getItem('treinador.setas')).toBe('off')
    fireEvent.click(screen.getByRole('checkbox', { name: 'Mostrar setas' }))
    expect(shownArrows()).toHaveLength(2)
    expect(window.localStorage.getItem('treinador.setas')).toBe('on')
  })
})

describe('Revisão: ver o melhor lance também fora da aba Lance', () => {
  async function openResumo(ply: number) {
    stubGame(gameDetail({ moves }))
    renderApp(`/partidas/1?tab=resumo&ply=${ply}`)
    await screen.findByRole('list', { name: 'Faixa de lances' })
  }

  it('na aba Resumo o botão do tabuleiro oferece "Ver o melhor lance" só para o lance selecionado', async () => {
    await openResumo(4)
    expect(screen.queryByRole('button', { name: 'Ver antes do lance' })).toBeNull()
    expect(shownPosition()).toBe(afterFen(4))
    expect(shownArrows()).toEqual([])
    fireEvent.click(screen.getByRole('button', { name: 'Ver o melhor lance' }))
    expect(shownPosition()).toBe(moves[3].fen_before)
    expect(shownArrows()).toHaveLength(2)
    expect(screen.getByRole('button', { name: 'Ver depois do lance' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Próximo lance' }))
    expect(shownPosition()).toBe(afterFen(5))
    expect(shownArrows()).toEqual([])
    fireEvent.click(screen.getByRole('button', { name: 'Lance anterior' }))
    expect(shownPosition()).toBe(afterFen(4))
    fireEvent.click(screen.getByRole('button', { name: 'Ver o melhor lance' }))
    fireEvent.click(screen.getByRole('button', { name: 'Ver depois do lance' }))
    expect(shownPosition()).toBe(afterFen(4))
  })

  it('na aba Lance continua um só botão "Ver o melhor lance", o do cartão', async () => {
    await open(4)
    expect(screen.getAllByRole('button', { name: 'Ver o melhor lance' })).toHaveLength(1)
    expect(document.querySelector('.board-caption button')).toBeNull()
  })
})
