import { fireEvent, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { gameDetail, gameItem, gameMove, renderApp, stubGame } from './test/revisao'

vi.mock('react-chessboard', () => ({ Chessboard: () => null }))

afterEach(() => {
  vi.unstubAllGlobals()
})

const bar = () => screen.getByRole('meter', { name: /Avaliação da posição/ })

describe('Revisão: barra de avaliação', () => {
  const moves = [
    gameMove({ ply: 1, eval_before: { cp: 20, mate: null }, eval_after: { cp: 150, mate: null }, classification: null }),
    gameMove({ ply: 2, san: 'c5', uci: 'c7c5', eval_before: { cp: 150, mate: null }, eval_after: { cp: null, mate: 3 }, classification: null }),
    gameMove({ ply: 3, san: 'Nf3', uci: 'g1f3', eval_before: { cp: null, mate: 3 }, eval_after: null, classification: null }),
  ]

  it('mostra 0,0 na posição inicial e acompanha o lance em que a revisão está', async () => {
    stubGame(gameDetail({ moves }))
    renderApp('/partidas/1')
    await screen.findByText('Posição inicial. Avance para ver os lances.')
    expect(bar()).toHaveAttribute('aria-valuenow', '50')
    expect(screen.getByText('0,0')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Próximo lance' }))
    expect(screen.getByText('+1,5')).toBeInTheDocument()
    expect(Number(bar().getAttribute('aria-valuenow'))).toBeGreaterThan(50)
  })

  it('mate aparece como M3 e o outro lado como -M3', async () => {
    stubGame(gameDetail({ moves }))
    renderApp('/partidas/1?ply=2')
    expect(await screen.findByText('M3')).toBeInTheDocument()
    expect(bar()).toHaveAttribute('aria-valuenow', '100')
  })

  it('é sempre do ponto de vista de quem joga: de pretas o valor troca de sinal', async () => {
    stubGame(gameDetail({ game: gameItem({ color: 'black' }), moves }))
    renderApp('/partidas/1?ply=1')
    expect(await screen.findByText('-1,5')).toBeInTheDocument()
    expect(Number(bar().getAttribute('aria-valuenow'))).toBeLessThan(50)
  })

  it('sem avaliação no lance a barra fica indisponível, sem erro', async () => {
    stubGame(gameDetail({ moves }))
    renderApp('/partidas/1?ply=3')
    expect(await screen.findByRole('img', { name: 'Avaliação da posição: indisponível' })).toBeInTheDocument()
    expect(screen.queryByRole('meter')).toBeNull()
  })

  it('numa classificação, "ver antes do lance" mostra a avaliação de antes', async () => {
    stubGame(
      gameDetail({
        moves: [gameMove({ ply: 1, eval_before: { cp: 20, mate: null }, eval_after: { cp: -300, mate: null }, classification: 'blunder' })],
      }),
    )
    renderApp('/partidas/1?ply=1')
    expect(await screen.findByText('+0,2')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Ver depois do lance' }))
    expect(screen.getByText('-3,0')).toBeInTheDocument()
  })

  it('partida não analisada: barra indisponível', async () => {
    stubGame(gameDetail({ game: gameItem({ analysis_status: 'pending' }), moves: [gameMove({ eval_before: null, eval_after: null, classification: null })] }))
    renderApp('/partidas/1')
    expect(await screen.findByRole('img', { name: 'Avaliação da posição: indisponível' })).toBeInTheDocument()
  })
})
