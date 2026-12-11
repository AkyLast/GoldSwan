import { act, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter, useLocation } from 'react-router'
import { App } from './App'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { classCounts, criticalMoments, openingSentence, phaseLosses } from './summary'
import { gameDetail, gameItem, gameMove, renderApp, stubGame } from './test/revisao'

let where = ''
function Probe() {
  const location = useLocation()
  where = location.pathname + location.search
  return null
}
const renderTracked = (path: string) =>
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
      <Probe />
    </MemoryRouter>,
  )

vi.mock('react-chessboard', () => ({ Chessboard: () => null }))

afterEach(() => {
  vi.unstubAllGlobals()
  window.localStorage.clear()
})

const M = '−'

const moves = [
  gameMove({ ply: 1, san: 'e4', phase: 'opening', classification: null, win_chance_loss: 0 }),
  gameMove({ ply: 2, san: 'e5', phase: 'opening', by_user: false, classification: null, win_chance_loss: 1 }),
  gameMove({ ply: 3, san: 'Qh5', phase: 'opening', classification: 'inaccuracy', win_chance_loss: 6.4 }),
  gameMove({ ply: 4, san: 'Nc6', phase: 'middlegame', by_user: false, classification: null, win_chance_loss: 0 }),
  gameMove({ ply: 5, san: 'Bc4', phase: 'middlegame', classification: 'blunder', win_chance_loss: 33.2 }),
  gameMove({ ply: 6, san: 'Nf6', phase: 'middlegame', by_user: false, classification: null, win_chance_loss: 0 }),
  gameMove({ ply: 7, san: 'Nf3', phase: 'endgame', classification: 'mistake', win_chance_loss: 12.1 }),
  gameMove({ ply: 8, san: 'd6', phase: 'endgame', by_user: false, classification: null, win_chance_loss: 0 }),
  gameMove({ ply: 9, san: 'd3', phase: 'endgame', classification: 'mistake', win_chance_loss: 11 }),
]

describe('summary.ts', () => {
  it('soma a perda do usuário por fase e ignora os lances do adversário', () => {
    expect(phaseLosses(moves).map((p) => [p.phase, p.moves, p.loss])).toEqual([
      ['opening', 2, 6.4],
      ['middlegame', 1, 33.2],
      ['endgame', 2, 23.1],
    ])
    expect(phaseLosses([]).every((p) => p.loss === 0 && p.moves === 0)).toBe(true)
  })

  it('conta por classe, e o adversário só aparece quando há classe dele', () => {
    const base = classCounts(moves)
    expect(base.rows.map((r) => [r.id, r.you, r.opponent])).toEqual([
      ['inaccuracy', 1, 0],
      ['mistake', 2, 0],
      ['blunder', 1, 0],
    ])
    expect(base.opponentKnown).toBe(false)
    const others = classCounts([gameMove({ ply: 2, by_user: false, classification: 'mistake' })])
    expect(others.rows[1]).toMatchObject({ you: 0, opponent: 1 })
    const both = classCounts([...moves, gameMove({ ply: 10, by_user: false, classification: 'blunder' })])
    expect(both.opponentKnown).toBe(true)
    expect(both.rows[2]).toMatchObject({ you: 1, opponent: 1 })
  })

  it('os 3 momentos críticos são os de maior perda do usuário, em ordem', () => {
    expect(criticalMoments(moves).map((m) => m.ply)).toEqual([5, 7, 9])
    expect(criticalMoments(moves, 2).map((m) => m.ply)).toEqual([5, 7])
    expect(criticalMoments([gameMove({ classification: null })])).toEqual([])
    const tie = [
      gameMove({ ply: 9, classification: 'mistake', win_chance_loss: 10 }),
      gameMove({ ply: 3, classification: 'mistake', win_chance_loss: 10 }),
    ]
    expect(criticalMoments(tie).map((m) => m.ply)).toEqual([3, 9])
  })

  it('a frase da abertura depende de o primeiro erro estar nela', () => {
    const game = { opening_name: 'Italian Game', eco: 'C50' }
    expect(openingSentence(game, moves)).toBe('Abertura: Italian Game (C50). Seu primeiro erro foi no lance 2 (Qh5), ainda na abertura.')
    expect(openingSentence(game, moves.slice(0, 2))).toBe('Abertura: Italian Game (C50). Você passou por ela sem erros marcados.')
    expect(openingSentence({ opening_name: 'Sicilian', eco: null }, [])).toBe('Abertura: Sicilian.')
  })
})

describe('Revisão: abas', () => {
  const tabs = () => screen.getByRole('tablist', { name: 'Painel da revisão' })

  it('começa em Lance, com Resumo e Linhas (desligada) ao lado', async () => {
    stubGame(gameDetail({ moves }))
    renderApp('/partidas/1')
    await screen.findByRole('tablist')
    const lance = within(tabs()).getByRole('tab', { name: 'Lance' })
    expect(lance).toHaveAttribute('aria-selected', 'true')
    expect(lance.tabIndex).toBe(0)
    expect(within(tabs()).getByRole('tab', { name: 'Resumo' }).tabIndex).toBe(-1)
    const lines = within(tabs()).getByRole('tab', { name: 'Linhas' })
    expect(lines).toHaveAttribute('aria-disabled', 'true')
    expect(lines).toHaveAccessibleDescription('Disponível com a análise profunda das linhas.')
    expect(screen.getByRole('tabpanel')).toHaveAttribute('aria-labelledby', 'review-tab-lance')
    expect(screen.getByRole('heading', { name: 'Lance atual' })).toBeInTheDocument()
  })

  it('a aba e o lance ficam na URL, e voltar a Lance tira a aba sem perder o lance', async () => {
    stubGame(gameDetail({ moves }))
    renderTracked('/partidas/1?ply=3')
    await screen.findByRole('tablist')
    fireEvent.click(within(tabs()).getByRole('tab', { name: 'Resumo' }))
    expect(where).toBe('/partidas/1?ply=3&tab=resumo')
    fireEvent.click(within(tabs()).getByRole('tab', { name: 'Lance' }))
    expect(where).toBe('/partidas/1?ply=3')
    fireEvent.click(screen.getByRole('button', { name: 'Próximo lance' }))
    expect(where).toBe('/partidas/1?ply=4')
    fireEvent.click(within(tabs()).getByRole('tab', { name: 'Resumo' }))
    fireEvent.click(within(tabs()).getByRole('tab', { name: 'Lance' }))
    fireEvent.click(screen.getByRole('button', { name: 'Primeiro lance' }))
    expect(where).toBe('/partidas/1')
  })

  it('mudar de lance pelo teclado com o Resumo aberto não o fecha; escolher um momento volta a Lance', async () => {
    stubGame(gameDetail({ moves }))
    renderTracked('/partidas/1?tab=resumo&ply=2')
    await screen.findByRole('tablist')
    await act(async () => {})
    expect(where).toBe('/partidas/1?tab=resumo&ply=2')
    fireEvent.keyDown(document.body, { key: 'ArrowRight' })
    expect(where).toBe('/partidas/1?tab=resumo&ply=3')
    fireEvent.click(document.querySelector('.critical-moments button')!)
    expect(where).toBe('/partidas/1?ply=5')
  })

  it('"Linhas" não muda nada ao clicar', async () => {
    stubGame(gameDetail({ moves }))
    renderApp('/partidas/1')
    await screen.findByRole('tablist')
    fireEvent.click(within(tabs()).getByRole('tab', { name: 'Linhas' }))
    expect(within(tabs()).getByRole('tab', { name: 'Lance' })).toHaveAttribute('aria-selected', 'true')
  })

  it('aba na URL: ?tab=resumo abre o Resumo e uma aba inválida cai em Lance', async () => {
    stubGame(gameDetail({ moves }))
    const first = renderApp('/partidas/1?tab=resumo&ply=3')
    await screen.findByRole('tablist')
    expect(within(tabs()).getByRole('tab', { name: 'Resumo' })).toHaveAttribute('aria-selected', 'true')
    expect(screen.getByRole('heading', { name: 'Quanto você perdeu em cada fase' })).toBeInTheDocument()
    first.unmount()
    renderApp('/partidas/1?tab=linhas')
    await screen.findByRole('tablist')
    expect(within(tabs()).getByRole('tab', { name: 'Lance' })).toHaveAttribute('aria-selected', 'true')
  })

  it('setas, Home e End movem a seleção e o foco, só entre as abas ligadas', async () => {
    stubGame(gameDetail({ moves }))
    renderApp('/partidas/1')
    await screen.findByRole('tablist')
    await act(async () => {})
    const lance = within(tabs()).getByRole('tab', { name: 'Lance' })
    const resumo = within(tabs()).getByRole('tab', { name: 'Resumo' })
    lance.focus()
    fireEvent.keyDown(lance, { key: 'ArrowRight' })
    expect(resumo).toHaveAttribute('aria-selected', 'true')
    expect(document.activeElement).toBe(resumo)
    expect(resumo.tabIndex).toBe(0)
    fireEvent.keyDown(resumo, { key: 'ArrowRight' })
    expect(lance).toHaveAttribute('aria-selected', 'true')
    expect(document.activeElement).toBe(lance)
    fireEvent.keyDown(lance, { key: 'ArrowLeft' })
    expect(resumo).toHaveAttribute('aria-selected', 'true')
    fireEvent.keyDown(resumo, { key: 'Home' })
    expect(lance).toHaveAttribute('aria-selected', 'true')
    fireEvent.keyDown(lance, { key: 'End' })
    expect(resumo).toHaveAttribute('aria-selected', 'true')
    expect(within(tabs()).getByRole('tab', { name: 'Linhas' })).toHaveAttribute('aria-selected', 'false')
  })

  it('as setas das abas não mudam o lance da partida', async () => {
    stubGame(gameDetail({ moves }))
    renderApp('/partidas/1?ply=3')
    await screen.findByRole('tablist')
    await act(async () => {})
    const lance = within(tabs()).getByRole('tab', { name: 'Lance' })
    lance.focus()
    fireEvent.keyDown(lance, { key: 'ArrowRight' })
    fireEvent.click(within(tabs()).getByRole('tab', { name: 'Lance' }))
    expect(screen.getByText('Posição antes de 2. Qh5')).toBeInTheDocument()
  })
})

describe('Revisão: resumo', () => {
  const tabs = () => screen.getByRole('tablist', { name: 'Painel da revisão' })
  const open = async (extra: Record<string, unknown> = {}, detail = gameDetail({ moves })) => {
    stubGame(detail, extra)
    renderApp('/partidas/1?tab=resumo')
    await screen.findByRole('tablist')
  }

  it('mostra a abertura, as perdas por fase, a contagem por classe e os momentos críticos', async () => {
    await open()
    expect(screen.getByText('Abertura: Italian Game (C50). Seu primeiro erro foi no lance 2 (Qh5), ainda na abertura.')).toBeInTheDocument()
    const phases = within(screen.getByRole('heading', { name: 'Quanto você perdeu em cada fase' }).closest('section, div.card') as HTMLElement)
    expect(phases.getByText('6,4 pontos')).toBeInTheDocument()
    expect(phases.getByText('33,2 pontos')).toBeInTheDocument()
    expect(phases.getByText('23,1 pontos')).toBeInTheDocument()
    const table = within(screen.getByRole('table'))
    expect(table.getByRole('row', { name: /Erro\s*2\s*—/ })).toBeInTheDocument()
    expect(screen.getByText('Os lances do adversário ainda não são classificados.')).toBeInTheDocument()
    expect(document.querySelectorAll('.critical-moments li')).toHaveLength(3)
  })

  it('cada momento crítico leva ao lance e volta para a aba Lance', async () => {
    await open()
    const buttons = screen.getAllByRole('button', { name: new RegExp(`Capivarada|Erro`) }).filter((b) => b.closest('.critical-moments'))
    expect(buttons.map((b) => b.textContent)).toEqual([
      `3. Bc4Capivarada${M}33,2`,
      `4. Nf3Erro${M}12,1`,
      `5. d3Erro${M}11,0`,
    ])
    fireEvent.click(buttons[0])
    expect(within(tabs()).getByRole('tab', { name: 'Lance' })).toHaveAttribute('aria-selected', 'true')
    expect(screen.getByText('Posição antes de 3. Bc4')).toBeInTheDocument()
  })

  it('partida sem análise: só o convite, sem números', async () => {
    await open({}, gameDetail({ game: gameItem({ analysis_status: 'pending' }), moves }))
    expect(screen.getByText(/Analise esta partida para ver o resumo/)).toBeInTheDocument()
    expect(screen.queryByRole('table')).toBeNull()
  })

  it('táticas da partida: miniatura e "Treinar"; sem táticas o bloco some', async () => {
    const fen = 'rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1'
    await open({
      '/api/puzzles': { items: [{ id: 17, game_id: 1, ply: 5, move_number: 3, fen, color: 'white' }], total: 1 },
    })
    expect(await screen.findByRole('heading', { name: 'Táticas desta partida' })).toBeInTheDocument()
    const train = screen.getByRole('link', { name: 'Treinar' })
    expect(train.getAttribute('href')).toContain('puzzle=17')
  })

  it('pede só as táticas desta partida', async () => {
    await open({ '/api/puzzles': { items: [], total: 0 } })
    await act(async () => {})
    const urls = (fetch as unknown as { mock: { calls: unknown[][] } }).mock.calls.map((call) => String(call[0]))
    expect(urls.find((url) => url.includes('/api/puzzles'))).toContain('game_id=1')
  })

  it('sem erros do usuário não há momentos críticos nem linhas zeradas', async () => {
    await open({}, gameDetail({ moves: [gameMove({ ply: 1, classification: 'mistake', win_chance_loss: 0 })] }))
    expect(screen.queryByRole('heading', { name: 'Momentos críticos' })).toBeNull()
  })

  it('sem táticas (lista vazia) o bloco não aparece', async () => {
    await open({ '/api/puzzles': { items: [], total: 0 } })
    await act(async () => {})
    expect(screen.queryByRole('heading', { name: 'Táticas desta partida' })).toBeNull()
  })
})

describe('Revisão: gráfico', () => {
  it('é uma área preenchida e tem a lista equivalente dos lances marcados', async () => {
    stubGame(gameDetail({ moves }))
    const view = renderApp('/partidas/1')
    await screen.findByRole('slider', { name: 'Sua chance de vitória ao longo da partida' })
    expect(view.container.querySelector('polygon.chart-area')).not.toBeNull()
    const list = screen.getByRole('list', { name: 'Seus lances marcados' })
    const items = within(list).getAllByRole('button')
    expect(items).toHaveLength(4)
    fireEvent.click(items[1])
    expect(screen.getByText('Posição antes de 3. Bc4')).toBeInTheDocument()
    expect(within(list).getAllByRole('button')[1]).toHaveAttribute('aria-current', 'step')
  })
})
