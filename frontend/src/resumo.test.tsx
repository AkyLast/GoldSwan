import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { readFileSync } from 'node:fs'
import { MemoryRouter, useLocation } from 'react-router'
import { App } from './App'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { markClassOf, MARKED_CLASSES, moveClassOf } from './classes'
import { accuracySentence, classCounts, criticalMoments, openingSentence, phaseLosses } from './summary'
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

const notation = vi.hoisted(() => ({ seen: [] as boolean[] }))
vi.mock('react-chessboard', () => ({
  Chessboard: ({ options }: { options: { showNotation?: boolean } }) => {
    notation.seen.push(options.showNotation ?? true)
    return null
  },
}))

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
  it('tira a média da perda do usuário por lance em cada fase e ignora os lances do adversário', () => {
    const [opening, middlegame, endgame] = phaseLosses(moves)
    expect([opening.phase, opening.moves]).toEqual(['opening', 2])
    expect(opening.loss).toBeCloseTo(3.2, 10)
    expect([middlegame.phase, middlegame.moves, middlegame.loss]).toEqual(['middlegame', 1, 33.2])
    expect(endgame.moves).toBe(2)
    expect(endgame.loss).toBeCloseTo(11.55, 10)
    expect(phaseLosses([]).every((p) => p.loss === 0 && p.moves === 0)).toBe(true)
  })

  it('a média por fase não passa de 100 mesmo com muitos lances ruins e não arredonda antes de tirar a média', () => {
    const many = Array.from({ length: 8 }, (_, i) =>
      gameMove({ ply: 2 * i + 1, phase: 'middlegame', classification: 'blunder', win_chance_loss: 19.04 }),
    )
    const [, middle] = phaseLosses(many)
    expect(middle.loss).toBeCloseTo(19.04, 10)
    const odd = phaseLosses([
      gameMove({ ply: 1, phase: 'opening', win_chance_loss: 0.04 }),
      gameMove({ ply: 3, phase: 'opening', win_chance_loss: 0.05 }),
    ])[0]
    expect(odd.loss).toBeCloseTo(0.045, 10)
  })

  it('conta por classe, e o adversário só aparece quando há classe dele', () => {
    const base = classCounts({ moves })
    expect(base.rows.map((r) => [r.id, r.you, r.opponent])).toEqual([
      ['inaccuracy', 1, 0],
      ['mistake', 2, 0],
      ['blunder', 1, 0],
    ])
    expect(base.opponentKnown).toBe(false)
    const others = classCounts({ moves: [gameMove({ ply: 2, by_user: false, classification: 'mistake' })] })
    expect(others.rows[1]).toMatchObject({ you: 0, opponent: 1 })
    const both = classCounts({ moves: [...moves, gameMove({ ply: 10, by_user: false, classification: 'blunder' })] })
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
    expect(screen.getByRole('heading', { name: 'Perda média por lance em cada fase' })).toBeInTheDocument()
    first.unmount()
    renderApp('/partidas/1?tab=linhas')
    await screen.findByRole('tablist')
    expect(within(tabs()).getByRole('tab', { name: 'Lance' })).toHaveAttribute('aria-selected', 'true')
  })

  it('?tab inválido é tirado do endereço sem empilhar histórico, e ?tab=resumo fica', async () => {
    stubGame(gameDetail({ moves }))
    renderTracked('/partidas/1?tab=xyz&ply=3')
    await screen.findByRole('tablist')
    await waitFor(() => expect(where).toBe('/partidas/1?ply=3'))
    expect(within(tabs()).getByRole('tab', { name: 'Lance' })).toHaveAttribute('aria-selected', 'true')
  })

  it('?tab repetido vira um só: valor válido fica, inválido sai', async () => {
    stubGame(gameDetail({ moves }))
    renderTracked('/partidas/1?tab=resumo&tab=xyz&ply=3')
    await screen.findByRole('tablist')
    await waitFor(() => expect(where).toBe('/partidas/1?tab=resumo&ply=3'))
    cleanup()
    stubGame(gameDetail({ moves }))
    renderTracked('/partidas/1?tab=a&tab=b&ply=3')
    await screen.findByRole('tablist')
    await waitFor(() => expect(where).toBe('/partidas/1?ply=3'))
  })

  it('?tab=resumo válido não é reescrito', async () => {
    stubGame(gameDetail({ moves }))
    renderTracked('/partidas/1?tab=resumo&ply=3')
    await screen.findByRole('tablist')
    await act(async () => {})
    expect(where).toBe('/partidas/1?tab=resumo&ply=3')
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
    expect(screen.getByText('Posição depois de 2. Qh5')).toBeInTheDocument()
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
    const phases = within(screen.getByRole('heading', { name: 'Perda média por lance em cada fase' }).closest('section, div.card') as HTMLElement)
    expect(phases.getByText('3,2 pontos por lance (2 lances)')).toBeInTheDocument()
    expect(phases.getByText('33,2 pontos por lance (1 lance)')).toBeInTheDocument()
    expect(phases.getByText('11,6 pontos por lance (2 lances)')).toBeInTheDocument()
    const table = within(screen.getByRole('table'))
    expect(table.getByRole('row', { name: /Erro\s*2\s*—/ })).toBeInTheDocument()
    expect(screen.getByText('Os lances do adversário ainda não são classificados.')).toBeInTheDocument()
    expect(document.querySelectorAll('.critical-moments li')).toHaveLength(3)
  })

  const reviewV2 = {
    available: true,
    counts: {
      user: { brilliant: 0, great: 3, best: 14, excellent: 8, good: 6, inaccuracy: 3, missed_opportunity: 1, mistake: 2, blunder: 1 },
      opponent: { brilliant: 1, great: 1, best: 12, excellent: 9, good: 8, inaccuracy: 4, missed_opportunity: 0, mistake: 2, blunder: 0 },
    },
  }
  const classRules = {
    order: ['brilliant', 'great', 'best', 'excellent', 'good', 'inaccuracy', 'missed_opportunity', 'mistake', 'blunder'],
  }

  it('análise completa: as nove classes, na ordem da API, com as contagens dele e do adversário', async () => {
    await open({}, gameDetail({ moves, review: reviewV2, class_rules: classRules }))
    const rows = within(screen.getByRole('table')).getAllByRole('row').slice(1)
    expect(rows.map((row) => Array.from(row.children).map((cell) => cell.textContent?.trim()))).toEqual([
      ['Brilhante', '0', '1'],
      ['!Ótimo', '3', '1'],
      ['Melhor', '14', '12'],
      ['Excelente', '8', '9'],
      ['Bom', '6', '8'],
      ['Imprecisão', '3', '4'],
      ['Oportunidade perdida', '1', '0'],
      ['Erro', '2', '2'],
      ['Capivarada', '1', '0'],
    ])
    expect(screen.queryByText('Os lances do adversário ainda não são classificados.')).toBeNull()
  })

  it('review indisponível não usa contagens, mesmo que venham', () => {
    const result = classCounts({ moves, review: { available: false, counts: reviewV2.counts }, class_rules: classRules })
    expect(result.rows.map((row) => row.id)).toEqual(['inaccuracy', 'mistake', 'blunder'])
    expect(result.rows.map((row) => row.you)).toEqual([1, 2, 1])
  })

  it('segue a ordem que a API manda, sem fixar a do app', () => {
    const reversed = [...classRules.order].reverse()
    const result = classCounts({ moves, review: reviewV2, class_rules: { order: reversed } })
    expect(result.rows.map((row) => row.id)).toEqual(reversed)
    expect(classCounts({ moves, review: reviewV2 }).rows).toHaveLength(9)
  })

  it('análise rápida (review indisponível) volta às três classes de erro contadas dos lances', async () => {
    await open({}, gameDetail({ moves, review: { available: false, counts: null }, class_rules: classRules }))
    const rows = within(screen.getByRole('table')).getAllByRole('row').slice(1)
    expect(rows).toHaveLength(3)
    expect(screen.getByText('Os lances do adversário ainda não são classificados.')).toBeInTheDocument()
  })

  it('classe que a API não conhece aparece neutra, e contagem ausente vale zero', () => {
    const result = classCounts({
      moves,
      review: { available: true, counts: { user: { great: 2 }, opponent: {} } },
      class_rules: { order: ['great', 'nova_classe'] },
    })
    expect(result.rows.map((row) => [row.id, row.label, row.you, row.opponent])).toEqual([
      ['great', 'Ótimo', 2, 0],
      ['nova_classe', 'Sem classe conhecida', 0, 0],
    ])
  })

  it('depois de escolher um momento crítico o foco vai para o lance atual da faixa', async () => {
    await open()
    const button = document.querySelector<HTMLElement>('.critical-moments button')!
    button.focus()
    fireEvent.click(button)
    await waitFor(() => expect(document.activeElement).toBe(document.querySelector('.move-strip-list [aria-current]')))
    expect(document.activeElement).not.toBe(document.body)
    expect(document.activeElement?.getAttribute('aria-label')).toMatch(/^Lance 3 das brancas: Bc4/)
  })

  it('a nota da aba Linhas fica fora do tablist, e a aba continua descrita por ela', async () => {
    await open()
    const list = screen.getByRole('tablist', { name: 'Painel da revisão' })
    const note = document.getElementById('review-tab-linhas-note')!
    expect(note).toBeInTheDocument()
    expect(list.contains(note)).toBe(false)
    expect(within(list).getByRole('tab', { name: 'Linhas' })).toHaveAccessibleDescription('Disponível com a análise profunda das linhas.')
    expect(Array.from(list.children).every((child) => child.getAttribute('role') === 'tab')).toBe(true)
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
    expect(screen.getByText('Posição depois de 3. Bc4')).toBeInTheDocument()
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
    const train = screen.getByRole('link', { name: 'Treinar a tática do lance 3' })
    expect(train.getAttribute('href')).toContain('puzzle=17')
    expect(notation.seen).toContain(false)
    expect(notation.seen).toContain(true)
  })

  it('táticas em ordem de lance e com o lance no nome do link', async () => {
    const fen = 'rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1'
    const items = [
      { id: 30, game_id: 1, ply: 40, move_number: 20, fen, color: 'white' },
      { id: 31, game_id: 1, ply: 6, move_number: 3, fen, color: 'white' },
      { id: 32, game_id: 1, ply: 20, move_number: 10, fen, color: 'white' },
    ]
    await open({ '/api/puzzles': { items, total: 3 } })
    await screen.findByRole('heading', { name: 'Táticas desta partida' })
    const links = screen.getAllByRole('link', { name: /^Treinar a tática do lance/ })
    expect(Array.from(document.querySelectorAll('.tactic-move')).map((el) => el.textContent)).toEqual(['Lance 3', 'Lance 10', 'Lance 20'])
    expect(links.map((link) => link.getAttribute('aria-label'))).toEqual([
      'Treinar a tática do lance 3',
      'Treinar a tática do lance 10',
      'Treinar a tática do lance 20',
    ])
    expect(links.map((link) => link.getAttribute('href'))).toEqual([
      expect.stringContaining('puzzle=31'),
      expect.stringContaining('puzzle=32'),
      expect.stringContaining('puzzle=30'),
    ])
    expect(items.map((item) => item.id)).toEqual([30, 31, 32])
  })

  it('tática sem número de lance: link sem o número', async () => {
    const fen = 'rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1'
    await open({ '/api/puzzles': { items: [{ id: 5, game_id: 1, ply: 6, move_number: null, fen, color: 'white' }], total: 1 } })
    await screen.findByRole('heading', { name: 'Táticas desta partida' })
    expect(screen.getByRole('link', { name: 'Treinar esta tática' })).toBeInTheDocument()
    expect(document.querySelector('.tactic-move')).toBeNull()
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
    expect(screen.getByText('Posição depois de 3. Bc4')).toBeInTheDocument()
    expect(within(list).getAllByRole('button')[1]).toHaveAttribute('aria-current', 'step')
  })
})

describe('Revisão: resumo, estilo', () => {
  const css = readFileSync(`${process.cwd()}/src/styles/games.css`, 'utf8')

  it('momentos críticos e lista do gráfico centram o texto na altura do botão', () => {
    const block = css.match(/\.chart-items \.button,\s*\.critical-moments \.button \{([^}]*)\}/)
    expect(block?.[1]).toMatch(/align-items:\s*center/)
  })

  it('até 480 px a perda por fase vira rótulo e valor na primeira linha e a barra embaixo, sem estourar', () => {
    const phone = css.slice(css.indexOf('@media (max-width: 480px)'))
    expect(phone).toMatch(/\.phase-loss li \{[^}]*grid-template-columns:\s*auto minmax\(0, 1fr\)/)
    expect(phone).toMatch(/\.phase-loss-bar \{[^}]*grid-column:\s*1 \/ -1/)
    expect(phone).toMatch(/\.phase-loss-value \{[^}]*white-space:\s*normal/)
  })

  it('o rótulo da fase nunca é espremido: coluna do rótulo "auto" até 480 px e tudo empilhado até 360 px', () => {
    const phone = css.slice(css.indexOf('@media (max-width: 480px)'), css.indexOf('@media (max-width: 360px)'))
    expect(phone).not.toMatch(/grid-template-columns:\s*minmax\(0, 1fr\) auto/)
    const narrow = css.slice(css.indexOf('@media (max-width: 360px)'))
    expect(narrow).toMatch(/\.phase-loss li \{[^}]*grid-template-columns:\s*minmax\(0, 1fr\);/)
    expect(narrow).toMatch(/\.phase-loss-bar \{[^}]*grid-row:\s*auto;\s*order:\s*1/)
    expect(narrow).toMatch(/\.phase-loss-value \{[^}]*text-align:\s*left/)
  })

  it('o rótulo "Lance N" das táticas está estilizado', () => {
    expect(css).toMatch(/\.tactic-move \{/)
  })
})

describe('Revisão: lista do gráfico', () => {
  it('a chance de cada lance aparece com uma casa decimal, também quando é inteira', async () => {
    stubGame(gameDetail({ moves: [gameMove({ ply: 1, classification: 'blunder', win_chance_loss: 30, user_win_chance_after: 25 })] }))
    renderApp('/partidas/1')
    await screen.findByRole('tablist')
    expect(await screen.findByText(/sua chance 25,0%/)).toBeInTheDocument()
    expect(screen.queryByText(/sua chance 25%/)).toBeNull()
  })
})

describe('Revisão: a mesma classe em todo lugar (move_class com plano B em classification)', () => {
  const v2 = [
    gameMove({ ply: 1, san: 'e4', phase: 'opening', classification: null, move_class: 'best', win_chance_loss: 0 }),
    gameMove({ ply: 2, san: 'Qh5', phase: 'opening', classification: 'inaccuracy', move_class: 'missed_opportunity', win_chance_loss: 12 }),
    gameMove({ ply: 3, san: 'Bc4', phase: 'middlegame', classification: 'blunder', move_class: 'blunder', win_chance_loss: 33 }),
  ]
  const review = {
    available: true,
    counts: {
      user: { brilliant: 0, great: 0, best: 1, excellent: 0, good: 0, inaccuracy: 0, missed_opportunity: 1, mistake: 0, blunder: 1 },
      opponent: {},
    },
  }
  const detail = gameDetail({ moves: v2, review, class_rules: { order: ['best', 'missed_opportunity', 'blunder'] }, game: gameItem({ errors: { inaccuracies: 1, mistakes: 0, blunders: 1 } }) })

  it('markClassOf e moveClassOf: move_class vence; sem ela vale classification; só erros são marcados', () => {
    expect(moveClassOf({ move_class: 'missed_opportunity', classification: 'inaccuracy' })).toBe('missed_opportunity')
    expect(moveClassOf({ move_class: undefined, classification: 'mistake' })).toBe('mistake')
    expect(moveClassOf({ move_class: null, classification: null })).toBeNull()
    expect(moveClassOf({ move_class: 'best', classification: null })).toBe('best')
    expect(markClassOf({ move_class: 'best', classification: null })).toBeNull()
    expect(markClassOf({ move_class: 'missed_opportunity', classification: 'inaccuracy' })).toBe('missed_opportunity')
    expect(markClassOf({ classification: 'mistake' })).toBe('mistake')
  })

  it('momentos críticos, faixa, lista e cartão chamam o lance pelo mesmo nome da tabela', async () => {
    stubGame(detail)
    renderApp('/partidas/1?tab=resumo')
    await screen.findByRole('tablist')
    const moment = document.querySelector('.critical-moments li:nth-child(2) button')!
    expect(moment.textContent).toContain('Oportunidade perdida')
    expect(moment.textContent).not.toContain('Imprecisão')
    const chip = document.querySelector('.move-strip-list button[aria-label*="Qh5"]')!
    expect(chip.getAttribute('aria-label')).toContain('Oportunidade perdida')
  })

  it('o cabeçalho usa review.counts quando existe, e errors quando não', async () => {
    stubGame(detail)
    renderApp('/partidas/1')
    expect(await screen.findByText(/Seus erros: 0 imprecisões, 1 oportunidade perdida, 0 erros, 1 capivarada\./)).toBeInTheDocument()
    cleanup()
    stubGame(gameDetail({ moves: v2, game: gameItem({ errors: { inaccuracies: 1, mistakes: 0, blunders: 1 } }) }))
    renderApp('/partidas/1')
    expect(await screen.findByText(/Seus erros: 1 imprecisão, 0 erros, 1 capivarada\./)).toBeInTheDocument()
  })

  it('o gráfico e a lista dizem a classe completa do lance marcado', async () => {
    stubGame(detail)
    renderApp('/partidas/1')
    await screen.findByRole('tablist')
    const list = screen.getByRole('list', { name: 'Seus lances marcados' })
    expect(within(list).getAllByRole('button')[0].textContent).toContain('Oportunidade perdida')
    const plot = screen.getByRole('list', { name: 'Marcas dos seus lances no gráfico' }).closest('.card')!
    expect(plot.querySelector('svg:not([aria-hidden]) .chart-marker-missed_opportunity, svg[role] .chart-marker-missed_opportunity')).not.toBeNull()
    expect(plot.querySelector('svg:not([aria-hidden]) .chart-marker-inaccuracy, svg[role] .chart-marker-inaccuracy')).toBeNull()
    expect(within(screen.getByRole('list', { name: 'Marcas dos seus lances no gráfico' })).getAllByRole('listitem').map((li) => li.textContent)).toEqual([
      'Brilhante', 'Ótimo', 'Imprecisão', 'Oportunidade perdida', 'Erro', 'Capivarada',
    ])
  })

  it('o cartão do lance mostra a classe da etapa 9 mesmo em lance sem erro', async () => {
    stubGame(detail)
    renderApp('/partidas/1?ply=1')
    await screen.findByRole('tablist')
    expect(document.querySelector('.move-card-head')?.textContent).toContain('Melhor')
  })
})

describe('Revisão: quais classes levam marca', () => {
  const moves = [
    gameMove({ ply: 1, san: 'e4', classification: null, move_class: 'brilliant' }),
    gameMove({ ply: 2, san: 'e5', by_user: false, classification: null, move_class: 'best' }),
    gameMove({ ply: 3, san: 'Nf3', classification: null, move_class: 'great' }),
    gameMove({ ply: 4, san: 'Nc6', by_user: false, classification: null, move_class: 'excellent' }),
    gameMove({ ply: 5, san: 'Bc4', classification: null, move_class: 'good' }),
    gameMove({ ply: 6, san: 'Bc5', by_user: false, classification: 'inaccuracy', move_class: 'inaccuracy' }),
    gameMove({ ply: 7, san: 'O-O', classification: 'inaccuracy', move_class: 'missed_opportunity' }),
  ]

  it('brilhante, ótimo e as de erro são marcadas; melhor, excelente e bom não', () => {
    expect(moves.map((move) => markClassOf(move))).toEqual(['brilliant', null, 'great', null, null, 'inaccuracy', 'missed_opportunity'])
    expect(MARKED_CLASSES).toEqual(['brilliant', 'great', 'inaccuracy', 'missed_opportunity', 'mistake', 'blunder'])
  })

  it('a faixa e a lista do gráfico mostram só os marcados; o cartão mostra qualquer classe', async () => {
    stubGame(gameDetail({ moves, review: { available: true, counts: null } }))
    renderApp('/partidas/1?ply=5')
    await screen.findByRole('tablist')
    const strip = Array.from(document.querySelectorAll('.move-strip-list button')).map((b) => ({ san: b.textContent, marked: b.querySelector('.mark, .mark-seal') !== null }))
    expect(strip.filter((chip) => chip.marked).map((chip) => chip.san?.replace(/\W|[0-9]/g, ''))).toHaveLength(4)
    expect(document.querySelector('.move-strip-list button[aria-label*="Bc4"] .mark, .move-strip-list button[aria-label*="Bc4"] .mark-seal')).toBeNull()
    expect(document.querySelector('.move-strip-list button[aria-label*="e4"] .mark-seal-brilliant')).not.toBeNull()
    const list = screen.getByRole('list', { name: 'Seus lances marcados' })
    expect(within(list).getAllByRole('button')).toHaveLength(3)
    expect(document.querySelector('.move-card-head')?.textContent).toContain('Bom')
    cleanup()
    stubGame(gameDetail({ moves }))
    renderApp('/partidas/1?ply=1')
    await screen.findByRole('tablist')
    expect(document.querySelector('.board-badge .mark-seal-brilliant')).not.toBeNull()
    cleanup()
    stubGame(gameDetail({ moves }))
    renderApp('/partidas/1?ply=5')
    await screen.findByRole('tablist')
    expect(document.querySelector('.board-badge')).toBeNull()
  })
})

describe('Revisão: precisão da partida', () => {
  const withAccuracy = (accuracy: { user: number | null; opponent: number | null } | null) =>
    gameDetail({ moves, game: { ...gameItem(), accuracy } as never })

  it('mostra a precisão dos dois lados, discreta, com a explicação visível', async () => {
    stubGame(withAccuracy({ user: 91.1, opponent: 79.2 }))
    renderApp('/partidas/1?tab=resumo')
    const text = await screen.findByText('Precisão: 91,1% (você) · 79,2% (adversário)')
    const paragraph = text.closest('p')!
    expect(paragraph).toHaveClass('support')
    expect(paragraph.textContent).toBe('Precisão: 91,1% (você) · 79,2% (adversário) Média da precisão por lance (fórmula exponencial), informativo, não é rating.')
    expect(paragraph).not.toHaveAttribute('title')
  })

  it('com uma casa decimal mesmo quando é inteira, e só o lado que existe', async () => {
    stubGame(withAccuracy({ user: 90, opponent: null }))
    renderApp('/partidas/1?tab=resumo')
    expect(await screen.findByText('Precisão: 90,0% (você)')).toBeInTheDocument()
  })

  it('sem precisão (null ou ausente) não aparece nada', async () => {
    stubGame(withAccuracy(null))
    renderApp('/partidas/1?tab=resumo')
    await screen.findByRole('tablist')
    expect(screen.queryByText(/Precisão/)).toBeNull()
    cleanup()
    stubGame(withAccuracy({ user: null, opponent: null }))
    renderApp('/partidas/1?tab=resumo')
    await screen.findByRole('tablist')
    expect(screen.queryByText(/Precisão/)).toBeNull()
    expect(accuracySentence(undefined)).toBeNull()
  })
})
