import { fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { GameItem } from './api/types'
import { GameAccuracy } from './components/GameAccuracy'
import { accuracySentence, formatAccuracy, spokenAccuracy } from './summary'
import { gameDetail, gameItem, gameMove, renderApp, stubGame } from './test/revisao'

vi.mock('react-chessboard', () => ({ Chessboard: () => null }))

afterEach(() => {
  vi.unstubAllGlobals()
  window.localStorage.clear()
})

const moves = [gameMove({ ply: 1, classification: null }), gameMove({ ply: 2, san: 'e5', uci: 'e7e5', by_user: false, classification: null })]
const game = (extra: Partial<GameItem> & { accuracy?: { user: number | null; opponent: number | null } | null }) => {
  const { accuracy, ...item } = extra
  return { ...gameItem(item), accuracy }
}
const header = () => screen.getByRole('link', { name: /Como é calculada/ })

describe('Revisão: precisão no topo', () => {
  it('mostra a precisão do usuário e a do adversário com uma casa e %, com texto completo para leitor de tela', async () => {
    stubGame(gameDetail({ game: game({ accuracy: { user: 82.44, opponent: 71 } }), moves }))
    renderApp('/partidas/1')
    const link = await screen.findByRole('link', { name: /Como é calculada/ })
    expect(link).toHaveAccessibleName('Sua precisão: 82,4 por cento. Precisão do adversário: 71,0 por cento. Como é calculada: abre a aba Resumo')
    expect(link).toHaveTextContent('Precisãovocê 82,4%adversário 71,0%')
    expect(document.querySelector('.review-top')).toContainElement(link)
    expect(document.querySelector('.review-top')).toContainElement(screen.getByRole('link', { name: /Voltar para as partidas/ }))
  })

  it('o valor do topo é o mesmo formatado pelo Resumo (um só formatador)', async () => {
    stubGame(gameDetail({ game: game({ accuracy: { user: 91.06, opponent: 79.25 } }), moves }))
    renderApp('/partidas/1?tab=resumo')
    await screen.findByText(accuracySentence({ user: 91.06, opponent: 79.25 })!)
    expect(within(header()).getByText(formatAccuracy(91.06))).toBeInTheDocument()
    expect(within(header()).getByText(formatAccuracy(79.25))).toBeInTheDocument()
    expect(accuracySentence({ user: 91.06, opponent: 79.25 })).toBe(`Precisão: ${formatAccuracy(91.06)} (você) · ${formatAccuracy(79.25)} (adversário)`)
    expect(spokenAccuracy(91.06)).toBe('91,1 por cento')
  })

  it('sem precisão (null) o topo não mostra nada e não aparece o link do cálculo', async () => {
    stubGame(gameDetail({ game: game({ accuracy: null }), moves }))
    renderApp('/partidas/1')
    await screen.findByRole('list', { name: 'Faixa de lances' })
    expect(screen.queryByRole('link', { name: /Como é calculada/ })).toBeNull()
  })

  it('só uma das precisões: mostra só ela', async () => {
    stubGame(gameDetail({ game: game({ accuracy: { user: null, opponent: 66.66 } }), moves }))
    renderApp('/partidas/1')
    const link = await screen.findByRole('link', { name: /Como é calculada/ })
    expect(link).toHaveAccessibleName('Precisão do adversário: 66,7 por cento. Como é calculada: abre a aba Resumo')
    expect(link).not.toHaveTextContent('você')
  })

  it('partida não analisada não mostra precisão, mesmo que o valor chegue', async () => {
    stubGame(gameDetail({ game: game({ analysis_status: 'pending', accuracy: { user: 80, opponent: 70 } }), moves }))
    renderApp('/partidas/1')
    await screen.findByRole('list', { name: 'Faixa de lances' })
    expect(screen.queryByRole('link', { name: /Como é calculada/ })).toBeNull()
  })

  it('"Como é calculada" abre a aba Resumo, onde está a explicação', async () => {
    stubGame(gameDetail({ game: game({ accuracy: { user: 82.4, opponent: 71 } }), moves }))
    renderApp('/partidas/1?ply=2')
    const link = await screen.findByRole('link', { name: /Como é calculada/ })
    fireEvent.click(link)
    expect(await screen.findByText(/Média da precisão por lance/)).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: /Resumo/, selected: true })).toBeInTheDocument()
  })

  it('o componente sozinho não mostra cor de semáforo: só texto', () => {
    const { container } = render(
      <MemoryRouter>
        <GameAccuracy accuracy={{ user: 55, opponent: 90 }} to="?tab=resumo" />
      </MemoryRouter>,
    )
    expect(container.querySelectorAll('[style]')).toHaveLength(0)
  })
})
