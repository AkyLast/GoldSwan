import { act, fireEvent, screen, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { Chessboard } from 'react-chessboard'
import { gameDetail, gameItem, gameMove, renderApp, stubGame } from './test/revisao'

vi.mock('react-chessboard', () => {
  const calls: any[] = []
  function ChessboardMock(props: any) {
    calls.push(props.options)
    return null
  }
  ;(ChessboardMock as any).calls = calls
  return { Chessboard: ChessboardMock }
})

const lastOptions = () => ((Chessboard as any).calls as any[]).at(-1)

afterEach(() => {
  vi.unstubAllGlobals()
  window.localStorage.clear()
})

const barText = () => document.querySelector('.eval-bar-value')?.textContent
const bar = () => screen.getByRole('meter', { name: /Avaliação da posição/ })

describe('Revisão: barra de avaliação', () => {
  const moves = [
    gameMove({ ply: 1, eval_before: { cp: 20, mate: null }, eval_after: { cp: 150, mate: null }, win_chance_before: 51.8, win_chance_after: 63.5, classification: null }),
    gameMove({ ply: 2, san: 'c5', uci: 'c7c5', by_user: false, eval_before: { cp: 150, mate: null }, eval_after: { cp: null, mate: 3 }, win_chance_before: 36.5, win_chance_after: 0, classification: null }),
    gameMove({ ply: 3, san: 'Nf3', uci: 'g1f3', eval_before: { cp: null, mate: 3 }, eval_after: null, win_chance_before: 100, win_chance_after: null, classification: null }),
  ]
  const asBlack = (list: typeof moves) => list.map((m) => ({ ...m, by_user: !m.by_user }))
  const mating = (color: 'white' | 'black', byUser: boolean) =>
    gameMove({
      ply: color === 'white' ? 1 : 2,
      color,
      by_user: byUser,
      eval_before: { cp: null, mate: color === 'white' ? 1 : -1 },
      eval_after: { cp: null, mate: 0 },
      win_chance_before: 100,
      win_chance_after: 100,
      classification: null,
    })

  it('xeque-mate no tabuleiro (mate 0): 100% para quem deu e 0% para quem levou, sem texto de mate', async () => {
    stubGame(gameDetail({ moves: [mating('white', true)] }))
    const first = renderApp('/partidas/1?ply=1')
    await screen.findByRole('meter')
    expect(bar()).toHaveAttribute('aria-valuenow', '100')
    expect(barText()).toBeUndefined()
    expect(screen.queryByText(/M0/)).toBeNull()
    first.unmount()

    stubGame(gameDetail({ moves: [gameMove({ ply: 1 }), mating('black', false)] }))
    const second = renderApp('/partidas/1?ply=2')
    await screen.findByRole('meter')
    expect(bar()).toHaveAttribute('aria-valuenow', '0')
    expect(screen.queryByText(/M0/)).toBeNull()
    second.unmount()

    stubGame(gameDetail({ game: gameItem({ color: 'black' }), moves: [gameMove({ ply: 1, by_user: false }), mating('black', true)] }))
    renderApp('/partidas/1?ply=2')
    await screen.findByRole('meter')
    expect(bar()).toHaveAttribute('aria-valuenow', '100')
  })

  it('a barra usa a chance pronta do servidor, do ponto de vista do usuário', async () => {
    stubGame(
      gameDetail({
        moves: [gameMove({ ply: 1, eval_after: { cp: 10, mate: null }, win_chance_after: 71, classification: null })],
      }),
    )
    renderApp('/partidas/1?ply=1')
    await screen.findByRole('meter')
    expect(bar()).toHaveAttribute('aria-valuenow', '71')
  })

  it('mostra 0,0 na posição inicial e acompanha o lance em que a revisão está', async () => {
    stubGame(gameDetail({ moves }))
    renderApp('/partidas/1')
    await screen.findByText('Posição inicial. Avance para ver os lances.')
    expect(bar()).toHaveAttribute('aria-valuenow', '50')
    expect(barText()).toBe('0,0')
    fireEvent.click(screen.getByRole('button', { name: 'Próximo lance' }))
    expect(barText()).toBe('+1,5')
    expect(Number(bar().getAttribute('aria-valuenow'))).toBeGreaterThan(50)
  })

  it('mate aparece como M3 e o outro lado como -M3', async () => {
    stubGame(gameDetail({ moves }))
    renderApp('/partidas/1?ply=2')
    await screen.findByRole('meter')
    expect(barText()).toBe('M3')
    expect(bar()).toHaveAttribute('aria-valuenow', '100')
  })

  it('é sempre do ponto de vista de quem joga: de pretas o valor troca de sinal', async () => {
    stubGame(gameDetail({ game: gameItem({ color: 'black' }), moves: asBlack(moves) }))
    renderApp('/partidas/1?ply=1')
    await screen.findByRole('meter')
    expect(barText()).toBe('-1,5')
    expect(Number(bar().getAttribute('aria-valuenow'))).toBeLessThan(50)
  })

  it('sem avaliação no lance a barra fica indisponível, sem erro', async () => {
    stubGame(gameDetail({ moves }))
    renderApp('/partidas/1?ply=3')
    expect(await screen.findByRole('img', { name: 'Avaliação da posição: indisponível' })).toBeInTheDocument()
    expect(screen.queryByRole('meter')).toBeNull()
    expect(document.querySelector('.eval-bar')).toHaveClass('eval-bar-neutral')
    expect(screen.getByText('Sem avaliação')).toBeInTheDocument()
  })

  it('numa classificação, a barra mostra a avaliação de depois e "Ver o melhor lance" mostra a de antes', async () => {
    stubGame(
      gameDetail({
        moves: [gameMove({ ply: 1, eval_before: { cp: 20, mate: null }, eval_after: { cp: -300, mate: null }, win_chance_before: 51.8, win_chance_after: 24.9, classification: 'blunder' })],
      }),
    )
    renderApp('/partidas/1?ply=1')
    await screen.findByRole('meter')
    expect(barText()).toBe('-3,0')
    fireEvent.click(screen.getByRole('button', { name: 'Ver o melhor lance' }))
    expect(barText()).toBe('+0,2')
  })

  it('partida não analisada: barra indisponível', async () => {
    stubGame(gameDetail({ game: gameItem({ analysis_status: 'pending' }), moves: [gameMove({ eval_before: null, eval_after: null, classification: null })] }))
    renderApp('/partidas/1')
    expect(await screen.findByRole('img', { name: 'Avaliação da posição: indisponível' })).toBeInTheDocument()
  })
})

function manyMoves(count: number) {
  return Array.from({ length: count }, (_, i) =>
    gameMove({
      ply: i + 1,
      san: `m${i + 1}`,
      classification: i % 10 === 4 ? 'mistake' : null,
      by_user: i % 2 === 0,
    }),
  )
}

describe('Revisão: faixa de lances', () => {
  const strip = () => screen.getByRole('list', { name: 'Faixa de lances' })
  const chips = () => within(strip()).getAllByRole('button')

  it('mostra um botão por lance, com o atual marcado e a classe com nome para leitor de tela', async () => {
    stubGame(gameDetail({ moves: manyMoves(12) }))
    renderApp('/partidas/1?ply=5')
    await screen.findByRole('list', { name: 'Faixa de lances' })
    expect(chips()).toHaveLength(12)
    const current = chips().filter((c) => c.hasAttribute('aria-current'))
    expect(current).toHaveLength(1)
    expect(current[0]).toHaveTextContent('m5')
    expect(current[0]).toHaveTextContent('Erro')
    expect(chips()[0]).not.toHaveTextContent('Erro')
  })

  it('só o lance atual entra na ordem do Tab e o clique vai para o lance e para a URL', async () => {
    stubGame(gameDetail({ moves: manyMoves(12) }))
    renderApp('/partidas/1?ply=3')
    await screen.findByRole('list', { name: 'Faixa de lances' })
    expect(chips().filter((c) => c.tabIndex === 0)).toHaveLength(1)
    expect(chips()[2].tabIndex).toBe(0)
    fireEvent.click(chips()[7])
    expect(chips()[7]).toHaveAttribute('aria-current', 'step')
    expect(chips()[7].tabIndex).toBe(0)
    expect(chips()[2].tabIndex).toBe(-1)
    expect(screen.getByText('Posição depois de 4... m8')).toBeInTheDocument()
  })

  it('na posição inicial o primeiro lance é o alvo do Tab', async () => {
    stubGame(gameDetail({ moves: manyMoves(6) }))
    renderApp('/partidas/1')
    await screen.findByRole('list', { name: 'Faixa de lances' })
    expect(chips()[0].tabIndex).toBe(0)
    expect(chips().filter((c) => c.hasAttribute('aria-current'))).toHaveLength(0)
  })

  it('seta do teclado com o foco na faixa muda de lance e leva o foco junto', async () => {
    stubGame(gameDetail({ moves: manyMoves(12) }))
    renderApp('/partidas/1?ply=3')
    await screen.findByRole('list', { name: 'Faixa de lances' })
    await act(async () => {})
    chips()[2].focus()
    fireEvent.keyDown(chips()[2], { key: 'ArrowRight' })
    expect(chips()[3]).toHaveAttribute('aria-current', 'step')
    expect(document.activeElement).toBe(chips()[3])
    fireEvent.keyDown(chips()[3], { key: 'End' })
    expect(document.activeElement).toBe(chips()[11])
    fireEvent.keyDown(chips()[11], { key: 'Home' })
    expect(screen.getByText('Posição inicial')).toBeInTheDocument()
    expect(document.activeElement).toBe(chips()[0])
    expect(chips()[0].tabIndex).toBe(0)
    expect(chips()[11].tabIndex).toBe(-1)
  })

  it('o nome do lance tem lado, separador e classe: "Lance 3 das brancas: m5, Erro"', async () => {
    stubGame(gameDetail({ moves: manyMoves(12) }))
    renderApp('/partidas/1')
    await screen.findByRole('list', { name: 'Faixa de lances' })
    expect(chips()[4]).toHaveAccessibleName('Lance 3 das brancas: m5, Erro')
    expect(chips()[5]).toHaveAccessibleName('Lance 3 das pretas: m6')
  })

  it('não rouba o foco da faixa quando o lance muda por outro controle', async () => {
    stubGame(gameDetail({ moves: manyMoves(12) }))
    renderApp('/partidas/1?ply=3')
    await screen.findByRole('list', { name: 'Faixa de lances' })
    const next = screen.getByRole('button', { name: 'Próximo lance' })
    next.focus()
    fireEvent.click(next)
    expect(document.activeElement).toBe(next)
  })

  describe('rolagem', () => {
    const originals: Record<string, PropertyDescriptor | undefined> = {}
    const scrollTo = vi.fn()

    function stubLayout() {
      const define = (name: string, get: (el: HTMLElement) => number) => {
        originals[name] = Object.getOwnPropertyDescriptor(HTMLElement.prototype, name)
        Object.defineProperty(HTMLElement.prototype, name, {
          configurable: true,
          get(this: HTMLElement) {
            return get(this)
          },
        })
      }
      define('offsetWidth', () => 80)
      define('clientWidth', (el) => (el.classList.contains('move-strip-list') ? 400 : 80))
      define('offsetLeft', (el) => {
        const index = [...(el.closest('ol')?.querySelectorAll('button.move-chip') ?? [])].indexOf(el)
        return Math.max(0, index) * 90
      })
      Object.defineProperty(HTMLElement.prototype, 'scrollTo', { configurable: true, value: scrollTo, writable: true })
      Object.defineProperty(HTMLElement.prototype, 'scrollBy', { configurable: true, value: scrollTo, writable: true })
    }

    afterEach(() => {
      for (const [name, descriptor] of Object.entries(originals)) {
        if (descriptor) Object.defineProperty(HTMLElement.prototype, name, descriptor)
      }
      delete (HTMLElement.prototype as unknown as Record<string, unknown>).scrollTo
      delete (HTMLElement.prototype as unknown as Record<string, unknown>).scrollBy
      scrollTo.mockClear()
    })

    it('centraliza o lance atual e acompanha a navegação', async () => {
      stubLayout()
      stubGame(gameDetail({ moves: manyMoves(30) }))
      renderApp('/partidas/1?ply=11')
      await screen.findByRole('list', { name: 'Faixa de lances' })
      expect(scrollTo).toHaveBeenLastCalledWith({ left: 10 * 90 - (400 - 80) / 2, behavior: 'auto' })
      fireEvent.click(screen.getByRole('button', { name: 'Próximo lance' }))
      expect(scrollTo).toHaveBeenLastCalledWith({ left: 11 * 90 - (400 - 80) / 2, behavior: 'smooth' })
    })

    it('no começo da partida a rolagem não fica negativa', async () => {
      stubLayout()
      stubGame(gameDetail({ moves: manyMoves(30) }))
      renderApp('/partidas/1?ply=1')
      await screen.findByRole('list', { name: 'Faixa de lances' })
      expect(scrollTo).toHaveBeenLastCalledWith({ left: 0, behavior: 'auto' })
    })

    it('ir ao começo (Home) leva a faixa a 0 e o foco ao primeiro lance', async () => {
      stubLayout()
      stubGame(gameDetail({ moves: manyMoves(30) }))
      renderApp('/partidas/1?ply=20')
      await screen.findByRole('list', { name: 'Faixa de lances' })
      await act(async () => {})
      chips()[19].focus()
      scrollTo.mockClear()
      fireEvent.keyDown(chips()[19], { key: 'Home' })
      expect(scrollTo).toHaveBeenLastCalledWith({ left: 0, behavior: 'smooth' })
      expect(document.activeElement).toBe(chips()[0])
      fireEvent.click(screen.getByRole('button', { name: 'Último lance' }))
      fireEvent.click(screen.getByRole('button', { name: 'Primeiro lance' }))
      expect(scrollTo).toHaveBeenLastCalledWith({ left: 0, behavior: 'smooth' })
    })

    it('com movimento reduzido a rolagem é direta, ao navegar e ao paginar', async () => {
      stubLayout()
      vi.stubGlobal('matchMedia', (query: string) => ({
        matches: query === '(prefers-reduced-motion: reduce)',
        media: query,
        addEventListener: () => {},
        removeEventListener: () => {},
      }))
      stubGame(gameDetail({ moves: manyMoves(30) }))
      renderApp('/partidas/1?ply=11')
      await screen.findByRole('list', { name: 'Faixa de lances' })
      await act(async () => {})
      fireEvent.click(screen.getByRole('button', { name: 'Próximo lance' }))
      expect(scrollTo).toHaveBeenLastCalledWith({ left: 11 * 90 - (400 - 80) / 2, behavior: 'auto' })
      fireEvent.click(screen.getByRole('button', { name: 'Rolar a faixa de lances para a frente' }))
      expect(scrollTo).toHaveBeenLastCalledWith({ left: 320, behavior: 'auto' })
    })

    it('as setas das pontas rolam a faixa em páginas, sem entrar na ordem do Tab', async () => {
      stubLayout()
      stubGame(gameDetail({ moves: manyMoves(30) }))
      renderApp('/partidas/1?ply=11')
      await screen.findByRole('list', { name: 'Faixa de lances' })
      await act(async () => {})
      scrollTo.mockClear()
      const forward = screen.getByRole('button', { name: 'Rolar a faixa de lances para a frente' })
      const back = screen.getByRole('button', { name: 'Rolar a faixa de lances para trás' })
      expect(forward.tabIndex).toBe(-1)
      expect(back.tabIndex).toBe(-1)
      fireEvent.click(forward)
      expect(scrollTo).toHaveBeenLastCalledWith({ left: 320, behavior: 'smooth' })
      fireEvent.click(back)
      expect(scrollTo).toHaveBeenLastCalledWith({ left: -320, behavior: 'smooth' })
    })
  })

  it('100 lances: 100 botões, ir ao último e voltar sem problema', async () => {
    stubGame(gameDetail({ moves: manyMoves(100) }))
    renderApp('/partidas/1')
    await screen.findByRole('list', { name: 'Faixa de lances' })
    expect(chips()).toHaveLength(100)
    const all = chips()
    const last = screen.getByRole('button', { name: 'Último lance' })
    const first = screen.getByRole('button', { name: 'Primeiro lance' })
    const started = performance.now()
    fireEvent.click(last)
    expect(all[99]).toHaveAttribute('aria-current', 'step')
    expect(all[99].tabIndex).toBe(0)
    fireEvent.click(first)
    expect(all.filter((c) => c.hasAttribute('aria-current'))).toHaveLength(0)
    expect(performance.now() - started).toBeLessThan(2000)
  })

  it('a lista completa começa recolhida e continua navegável', async () => {
    stubGame(gameDetail({ moves: manyMoves(6) }))
    renderApp('/partidas/1')
    await screen.findByRole('list', { name: 'Faixa de lances' })
    const details = screen.getByText('Lista completa').closest('details')!
    expect(details).not.toHaveAttribute('open')
    expect(within(details).getByRole('list', { name: 'Lances' })).toBeInTheDocument()
  })
})

describe('Revisão: classes e setas no tabuleiro', () => {
  const moves = [
    gameMove({ ply: 1, san: 'e4', uci: 'e2e4', classification: null }),
    gameMove({ ply: 2, san: 'e5', uci: 'e7e5', by_user: false, classification: null }),
    gameMove({
      ply: 3,
      san: 'Qh5',
      uci: 'd1h5',
      classification: 'blunder',
      best: { san: 'Nf3', uci: 'g1f3' },
    }),
    gameMove({ ply: 4, san: 'Nc6', uci: 'b8c6', by_user: false, classification: null }),
    gameMove({ ply: 5, san: 'Bc4', uci: 'f1c4', classification: 'great' as unknown as 'mistake', best: { san: 'Bc4', uci: 'f1c4' } }),
    gameMove({ ply: 6, san: 'Nf6', uci: 'g8f6', by_user: false, classification: null }),
    gameMove({ ply: 7, san: 'Nf3', uci: 'g1f3', classification: 'inaccuracy', best: { san: 'd3', uci: 'd2d3' } }),
  ]
  const badge = () => document.querySelector<HTMLElement>('.board-badge')

  it('lance classificado: selo na casa de destino e as duas casas com a cor da classe', async () => {
    stubGame(gameDetail({ moves }))
    renderApp('/partidas/1?ply=5')
    await screen.findByText('Mostrar classes no tabuleiro')
    expect(badge()).toHaveAttribute('data-square', 'c4')
    expect(badge()!.querySelector('.mark-great')).not.toBeNull()
    const styles = lastOptions().squareStyles
    expect(Object.keys(styles).sort()).toEqual(['c4', 'f1'])
    expect(styles.c4.backgroundImage).toContain('--color-class-great')
    expect(styles.c4.backgroundImage).toContain('35%')
    expect(styles.f1.backgroundImage).toContain('--color-class-great')
  })

  it('cada classe usa a própria variável de cor', async () => {
    stubGame(gameDetail({ moves }))
    renderApp('/partidas/1?ply=7')
    await screen.findByText('Mostrar classes no tabuleiro')
    expect(lastOptions().squareStyles.f3.backgroundImage).toContain('--color-class-inaccuracy')
    expect(badge()!.querySelector('.mark-inaccuracy')).not.toBeNull()
  })

  it('lance sem classe: sem selo e com o realce simples de lance', async () => {
    stubGame(gameDetail({ moves }))
    renderApp('/partidas/1?ply=2')
    await screen.findByText('Mostrar classes no tabuleiro')
    expect(badge()).toBeNull()
    expect(lastOptions().squareStyles.e5.backgroundImage).toContain('--color-warning')
  })

  it('o selo vai para a casa certa com o tabuleiro virado para as pretas', async () => {
    stubGame(gameDetail({ game: gameItem({ color: 'black' }), moves }))
    renderApp('/partidas/1?ply=5')
    await screen.findByText('Mostrar classes no tabuleiro')
    expect(lastOptions().boardOrientation).toBe('black')
    expect(badge()).toHaveAttribute('data-square', 'c4')
    expect(badge()!.style.left).toBe('75%')
    expect(badge()!.style.top).toBe('37.5%')
  })

  it('o interruptor esconde selo e cores, volta ao realce de erro e lembra a escolha', async () => {
    stubGame(gameDetail({ moves }))
    const view = renderApp('/partidas/1?ply=3')
    const toggle = await screen.findByRole('checkbox', { name: 'Mostrar classes no tabuleiro' })
    expect(toggle).toBeChecked()
    fireEvent.click(toggle)
    expect(toggle).not.toBeChecked()
    expect(badge()).toBeNull()
    expect(lastOptions().squareStyles.h5.boxShadow).toContain('--color-danger')
    expect(window.localStorage.getItem('treinador.mostrar-classes')).toBe('off')
    view.unmount()
    renderApp('/partidas/1?ply=3')
    const again = await screen.findByRole('checkbox', { name: 'Mostrar classes no tabuleiro' })
    expect(again).not.toBeChecked()
    expect(badge()).toBeNull()
    fireEvent.click(again)
    expect(badge()).not.toBeNull()
    expect(window.localStorage.getItem('treinador.mostrar-classes')).toBe('on')
  })

  it('erro em "antes do lance": seta verde do melhor e vermelha do lance jogado; depois do lance, nenhuma', async () => {
    stubGame(gameDetail({ moves }))
    renderApp('/partidas/1?ply=3')
    await screen.findByText('Mostrar classes no tabuleiro')
    expect(lastOptions().arrows).toEqual([])
    fireEvent.click(screen.getByRole('button', { name: 'Ver o melhor lance' }))
    expect(lastOptions().arrows).toEqual([
      { startSquare: 'g1', endSquare: 'f3', color: 'var(--color-arrow-best)' },
      { startSquare: 'd1', endSquare: 'h5', color: 'var(--color-arrow-bad)' },
    ])
    fireEvent.click(screen.getByRole('button', { name: 'Ver depois do lance' }))
    expect(lastOptions().arrows).toEqual([])
  })

  it('o melhor lance jogado não tem seta, e lance não classificado como erro não tem seta vermelha', async () => {
    stubGame(gameDetail({ moves }))
    renderApp('/partidas/1?ply=5')
    await screen.findByText('Mostrar classes no tabuleiro')
    expect(lastOptions().arrows).toEqual([])
  })
})

describe('Revisão: cartão do lance', () => {
  const moves = [
    gameMove({ ply: 1, san: 'e4', uci: 'e2e4', classification: null, best: { san: 'e4', uci: 'e2e4' }, win_chance_before: 50, win_chance_after: 50, eval_after: { cp: 40, mate: null } }),
    gameMove({
      ply: 2,
      san: 'e5',
      uci: 'e7e5',
      by_user: false,
      classification: null,
      best: { san: 'c5', uci: 'c7c5' },
      win_chance_before: 50,
      win_chance_after: 50,
    }),
    gameMove({
      ply: 3,
      san: 'Qh5',
      uci: 'd1h5',
      classification: 'blunder',
      best: { san: 'Nf3', uci: 'g1f3' },
      win_chance_before: 52,
      win_chance_after: 31.5,
      eval_after: { cp: -90, mate: null },
    }),
  ]
  const card = () => screen.getByRole('heading', { name: 'Lance atual' }).closest('section, div.card')! as HTMLElement

  it('mostra classe, lance, chip de avaliação do ponto de vista do usuário e as frases', async () => {
    stubGame(gameDetail({ moves }))
    renderApp('/partidas/1?ply=3')
    await screen.findByText('Mostrar classes no tabuleiro')
    const c = within(card())
    expect(c.getByText('2. Qh5')).toBeInTheDocument()
    expect(c.getByText('Capivarada')).not.toHaveClass('visually-hidden')
    const after = c.getByText('Avaliação do motor depois do lance, do seu ponto de vista:').parentElement!
    expect(after).toHaveTextContent('-0,9')
    expect(after.querySelector('.eval-chip-when')).toHaveTextContent('depois')
    fireEvent.click(screen.getByRole('button', { name: 'Ver o melhor lance' }))
    const before = c.getByText('Avaliação do motor antes do lance, do seu ponto de vista:').parentElement!
    expect(before).toHaveTextContent('+0,2')
    expect(before.querySelector('.eval-chip-when')).toHaveTextContent('antes')
    expect(c.getByText('Sua chance de vitória caiu de 52,0% para 31,5% (\u221220,5).')).toBeInTheDocument()
    expect(c.getByText('O melhor era Nf3.')).toBeInTheDocument()
    expect(c.getByText('Você jogou este lance.')).toBeInTheDocument()
  })

  it('o chip troca de sinal quando o usuário joga de pretas', async () => {
    stubGame(gameDetail({ game: gameItem({ color: 'black' }), moves }))
    renderApp('/partidas/1?ply=1')
    await screen.findByText('Mostrar classes no tabuleiro')
    expect(within(card()).getByText('Avaliação do motor depois do lance, do seu ponto de vista:').parentElement).toHaveTextContent('-0,4')
  })

  it('"Ver o melhor lance" leva à posição de antes, com a seta e a legenda; some quando o lance foi o melhor', async () => {
    stubGame(gameDetail({ moves }))
    renderApp('/partidas/1?ply=2')
    await screen.findByText('Mostrar classes no tabuleiro')
    expect(document.querySelector('.board-legend')).toBeNull()
    const show = within(card()).getByRole('button', { name: 'Ver o melhor lance' })
    expect(show).not.toHaveAttribute('aria-pressed')
    fireEvent.click(show)
    expect(screen.getByText('Seta verde: melhor lance.')).toBeInTheDocument()
    expect(lastOptions().arrows).toEqual([{ startSquare: 'c7', endSquare: 'c5', color: 'var(--color-arrow-best)' }])
    expect(within(card()).queryByRole('button', { name: 'Ver o melhor lance' })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Ver depois do lance' }))
    expect(within(card()).getByRole('button', { name: 'Ver o melhor lance' })).toBeInTheDocument()
  })

  it('erro: a legenda cita as duas setas e o cartão tem o equivalente para leitor de tela', async () => {
    stubGame(gameDetail({ moves }))
    renderApp('/partidas/1?ply=3')
    await screen.findByText('Mostrar classes no tabuleiro')
    expect(document.querySelector('.board-legend')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Ver o melhor lance' }))
    expect(screen.getByText('Seta verde: melhor lance. Seta vermelha: lance jogado.')).toBeInTheDocument()
    expect(within(card()).getByText('Setas no tabuleiro: verde, melhor lance Nf3; vermelha, lance jogado Qh5.')).toBeInTheDocument()
    expect(
      screen.getByRole('img', { name: /Seta do melhor lance: de g1 para f3\. Seta vermelha do lance jogado: de d1 para h5\./ }),
    ).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Ver depois do lance' }))
    expect(document.querySelector('.board-legend')).toBeNull()
    expect(within(card()).queryByText(/Setas no tabuleiro/)).toBeNull()
  })

  it('lance que já foi o melhor não oferece "Ver o melhor lance"', async () => {
    stubGame(gameDetail({ moves }))
    renderApp('/partidas/1?ply=1')
    await screen.findByText('Mostrar classes no tabuleiro')
    expect(within(card()).queryByRole('button', { name: 'Ver o melhor lance' })).toBeNull()
    expect(within(card()).getByText('Foi o melhor lance segundo o motor.')).toBeInTheDocument()
  })

  it('"Explicar" fica desligado, sem ação, e diz por quê', async () => {
    stubGame(gameDetail({ moves }))
    renderApp('/partidas/1?ply=3')
    await screen.findByText('Mostrar classes no tabuleiro')
    const explain = within(card()).getByRole('button', { name: 'Explicar' })
    expect(explain).toHaveAttribute('aria-disabled', 'true')
    expect(explain).toHaveAccessibleDescription('A explicação escrita do lance ainda não está disponível.')
    const url = window.location.href
    fireEvent.click(explain)
    expect(window.location.href).toBe(url)
  })

  it('partida sem análise: só o lance, sem frases, sem chip e sem botões de análise', async () => {
    stubGame(
      gameDetail({
        game: gameItem({ analysis_status: 'pending' }),
        moves: [gameMove({ ply: 1, eval_before: null, eval_after: null, best: null, classification: null, win_chance_before: null, win_chance_after: null })],
      }),
    )
    renderApp('/partidas/1?ply=1')
    await screen.findByRole('heading', { name: 'Lance atual' })
    expect(screen.queryByText('Mostrar classes no tabuleiro')).toBeNull()
    const c = within(card())
    expect(c.getByText('1. e4')).toBeInTheDocument()
    expect(document.querySelector('.eval-chip')).toBeNull()
    expect(c.queryByText(/Sua chance de vitória/)).toBeNull()
    expect(c.queryByRole('button', { name: 'Ver o melhor lance' })).toBeNull()
  })

  it('partida não analisada ignora números que cheguem na resposta', async () => {
    stubGame(gameDetail({ game: gameItem({ analysis_status: 'pending' }), moves }))
    renderApp('/partidas/1?ply=3')
    await screen.findByRole('heading', { name: 'Lance atual' })
    const c = within(card())
    expect(c.queryByText(/Sua chance de vitória/)).toBeNull()
    expect(c.queryByText(/O melhor era/)).toBeNull()
    expect(c.queryByText(/Setas no tabuleiro/)).toBeNull()
  })
})
