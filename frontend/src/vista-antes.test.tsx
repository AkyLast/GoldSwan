import { fireEvent, screen, within } from '@testing-library/react'
import { Chess } from 'chess.js'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { gameDetail, gameMove, renderApp, stubGame } from './test/revisao'

afterEach(() => {
  vi.unstubAllGlobals()
  window.localStorage.clear()
})

const LINE = ['e4', 'e5', 'Nf3', 'Nc6']
const chess = new Chess()
const steps = LINE.map((san) => {
  const played = chess.move(san)
  return { fen: chess.fen(), before: played.before }
})

describe('Revisão: a vista de antes nomeia o melhor lance', () => {
  const moves = steps.map((step, index) =>
    gameMove({
      ply: index + 1,
      san: LINE[index],
      by_user: index % 2 === 0,
      fen_before: step.before,
      fen_after: step.fen,
      best: index === 2 ? { san: 'Bc4', uci: 'f1c4' } : { san: LINE[index], uci: 'e2e4' },
      uci: index === 2 ? 'g1f3' : 'e2e4',
    }),
  )

  async function open(path: string) {
    stubGame(gameDetail({ moves }))
    renderApp(path)
    await screen.findByRole('list', { name: 'Faixa de lances' })
  }

  it.each([
    ['com as setas ligadas', 'on'],
    ['com "Mostrar setas" desligado', 'off'],
  ])('no Resumo, %s', async (_, arrows) => {
    window.localStorage.setItem('treinador.setas', arrows)
    await open('/partidas/1?tab=resumo&ply=3')
    expect(screen.queryByText(/Melhor lance: Bc4/)).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Ver o melhor lance' }))
    expect(screen.getByText('Posição antes de 2. Nf3. Melhor lance: Bc4')).toBeVisible()
    const board = document.querySelector('.board')!
    expect(board.getAttribute('aria-label')).toContain('Melhor lance: Bc4.')
    expect(board.getAttribute('aria-label')!.includes('Seta do melhor lance')).toBe(arrows === 'on')
    fireEvent.click(screen.getByRole('button', { name: 'Ver depois do lance' }))
    expect(within(document.body).queryByText(/Melhor lance: Bc4/)).not.toBeInTheDocument()
  })

  it('quando o melhor lance foi o jogado, diz isso', async () => {
    await open('/partidas/1?tab=resumo&ply=1')
    fireEvent.click(screen.getByRole('button', { name: 'Ver antes do lance' }))
    expect(screen.getByText('Posição antes de 1. e4. Melhor lance: e4, o que foi jogado')).toBeVisible()
  })
})
