import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter, useNavigate } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { Sidebar } from './components/Sidebar'
import { App } from './App'

function setPhone(matches: boolean) {
  vi.stubGlobal('matchMedia', (query: string) => ({
    matches: matches && query === '(max-width: 640px)',
    media: query,
    addEventListener: () => {},
    removeEventListener: () => {},
  }))
}

afterEach(() => {
  vi.unstubAllGlobals()
})

const renderSidebar = (path = '/partidas') =>
  render(
    <MemoryRouter initialEntries={[path]}>
      <Sidebar user={{ name: 'alice', detail: 'Chess.com', initial: 'A' }} />
    </MemoryRouter>,
  )

const nav = () => screen.getByRole('navigation', { name: 'Principal' })

describe('menu lateral: região e alvo', () => {
  it('a barra lateral é uma região com nome, com a navegação Principal dentro', () => {
    setPhone(false)
    renderSidebar()
    const region = screen.getByRole('complementary', { name: 'Menu e conta' })
    expect(within(region).getByRole('navigation', { name: 'Principal' })).toBeInTheDocument()
  })
})

describe('navegação no computador', () => {
  it('seis itens no menu e o usuário no rodapé como cartão estático, sem botão nem seta', () => {
    setPhone(false)
    renderSidebar()
    expect(within(nav()).getAllByRole('link').map((a) => a.textContent)).toEqual([
      'Painel', 'Partidas', 'Aberturas', 'Treino', 'Dicas', 'Jogar',
    ])
    expect(screen.queryByRole('button', { name: /alice/ })).toBeNull()
    const chip = document.querySelector('.sidebar .user')!
    expect(chip).toHaveTextContent('alice')
    expect(chip).toHaveTextContent('Chess.com')
    expect(chip.tagName).toBe('DIV')
    expect(chip.querySelector('svg, button, a')).toBeNull()
  })
})

describe('navegação no celular (barra inferior)', () => {
  it('cinco itens, sem Dicas, com o nome "Principal" e o item atual marcado', () => {
    setPhone(true)
    renderSidebar('/treino')
    const links = within(nav()).getAllByRole('link')
    expect(links.map((a) => a.textContent)).toEqual(['Painel', 'Partidas', 'Aberturas', 'Treino', 'Jogar'])
    expect(within(nav()).getByRole('link', { name: 'Treino' })).toHaveAttribute('aria-current', 'page')
    expect(within(nav()).queryByRole('link', { name: 'Dicas' })).toBeNull()
    expect(within(nav()).getByRole('link', { name: 'Painel' })).not.toHaveAttribute('aria-current')
  })

  it('o usuário vira um botão que abre a lista com Dicas', () => {
    setPhone(true)
    renderSidebar()
    const button = screen.getByRole('button', { name: 'alice, Chess.com, mais telas e conta' })
    expect(button).toHaveAttribute('aria-expanded', 'false')
    expect(button).toHaveAttribute('aria-controls', 'user-menu-list')
    expect(screen.queryByRole('list', { name: 'Mais telas' })).toBeNull()
    fireEvent.click(button)
    expect(button).toHaveAttribute('aria-expanded', 'true')
    const list = screen.getByRole('list', { name: 'Mais telas' })
    expect(within(list).getByRole('link', { name: 'Dicas' })).toHaveAttribute('href', '/dicas')
    fireEvent.click(button)
    expect(screen.queryByRole('list', { name: 'Mais telas' })).toBeNull()
  })

  it('Escape fecha a lista e devolve o foco ao botão', () => {
    setPhone(true)
    renderSidebar()
    const button = screen.getByRole('button', { name: /alice/ })
    fireEvent.click(button)
    const link = screen.getByRole('link', { name: 'Dicas' })
    link.focus()
    fireEvent.keyDown(link, { key: 'Escape' })
    expect(screen.queryByRole('list', { name: 'Mais telas' })).toBeNull()
    expect(document.activeElement).toBe(button)
  })

  it('escolher a página atual também fecha a lista', () => {
    setPhone(true)
    renderSidebar('/dicas')
    const button = screen.getByRole('button', { name: /mais telas e conta/ })
    fireEvent.click(button)
    fireEvent.click(screen.getByRole('link', { name: 'Dicas' }))
    expect(button).toHaveAttribute('aria-expanded', 'false')
    expect(screen.queryByRole('list', { name: 'Mais telas' })).toBeNull()
  })

  it('escolher a página atual devolve o foco ao botão do usuário; outra página não mexe no foco', () => {
    setPhone(true)
    renderSidebar('/dicas')
    const button = screen.getByRole('button', { name: /mais telas e conta/ })
    fireEvent.click(button)
    fireEvent.click(screen.getByRole('link', { name: 'Dicas' }))
    expect(button).toHaveFocus()
  })

  it('o nome do botão contém o texto visível (nome e detalhe)', () => {
    setPhone(true)
    renderSidebar('/partidas')
    const button = screen.getByRole('button', { name: /mais telas e conta/ })
    const visible = button.textContent ?? ''
    expect(visible).toContain('alice')
    expect(visible).toContain('Chess.com')
    for (const part of ['alice', 'Chess.com']) expect(button.getAttribute('aria-label')).toContain(part)
    cleanup()
    render(<MemoryRouter><Sidebar user={{ name: 'bob' }} /></MemoryRouter>)
    expect(screen.getByRole('button', { name: 'bob, mais telas e conta' })).toBeInTheDocument()
  })

  it('o botão fica marcado quando a rota é de um item do menu, e só então', () => {
    setPhone(true)
    renderSidebar('/dicas')
    expect(screen.getByRole('button', { name: /mais telas e conta/ })).toHaveClass('user-button-active')
    cleanup()
    renderSidebar('/partidas/12')
    expect(screen.getByRole('button', { name: /mais telas e conta/ })).not.toHaveClass('user-button-active')
    cleanup()
    renderSidebar('/dicas/')
    expect(screen.getByRole('button', { name: /mais telas e conta/ })).toHaveClass('user-button-active')
  })

  it('apertar dentro do menu não o fecha', () => {
    setPhone(true)
    renderSidebar()
    fireEvent.click(screen.getByRole('button', { name: /alice/ }))
    fireEvent.mouseDown(screen.getByRole('link', { name: 'Dicas' }))
    expect(screen.getByRole('list', { name: 'Mais telas' })).toBeInTheDocument()
  })

  it('clicar fora fecha a lista', () => {
    setPhone(true)
    renderSidebar()
    fireEvent.click(screen.getByRole('button', { name: /alice/ }))
    fireEvent.mouseDown(document.body)
    expect(screen.queryByRole('list', { name: 'Mais telas' })).toBeNull()
  })

  it('escolher Dicas leva à tela e fecha a lista', async () => {
    setPhone(true)
    vi.stubGlobal('fetch', vi.fn(async () => new Promise<Response>(() => {})))
    render(
      <MemoryRouter initialEntries={['/partidas']}>
        <App />
      </MemoryRouter>,
    )
    await act(async () => {})
    fireEvent.click(screen.getByRole('button', { name: /Carregando|alice/ }))
    fireEvent.click(screen.getByRole('link', { name: 'Dicas' }))
    expect(await screen.findByRole('heading', { name: 'Dicas' })).toBeInTheDocument()
    expect(screen.queryByRole('list', { name: 'Mais telas' })).toBeNull()
    expect(screen.getByRole('button', { name: /Carregando|alice/ })).toHaveAttribute('aria-expanded', 'false')
  })
})

import { MENU_COLLAPSED_KEY } from './hooks/useMenuCollapsed'

describe('menu lateral recolhível', () => {
  afterEach(() => window.localStorage.clear())

  const toggle = () => screen.getByRole('button', { name: /(Recolher|Expandir) o menu/ })
  const sidebar = () => document.querySelector('.sidebar')!

  it('começa aberto, recolhe e expande pelo botão, e o estado fica no navegador', () => {
    setPhone(false)
    renderSidebar()
    expect(sidebar()).not.toHaveClass('sidebar-collapsed')
    expect(toggle()).toHaveAccessibleName('Recolher o menu')
    expect(toggle()).toHaveAttribute('aria-expanded', 'true')
    fireEvent.click(toggle())
    expect(sidebar()).toHaveClass('sidebar-collapsed')
    expect(toggle()).toHaveAccessibleName('Expandir o menu')
    expect(toggle()).toHaveAttribute('aria-expanded', 'false')
    expect(window.localStorage.getItem(MENU_COLLAPSED_KEY)).toBe('on')
    fireEvent.click(toggle())
    expect(sidebar()).not.toHaveClass('sidebar-collapsed')
    expect(window.localStorage.getItem(MENU_COLLAPSED_KEY)).toBe('off')
  })

  it('lembra o estado ao abrir de novo e mantém os nomes dos itens quando só há ícones', () => {
    window.localStorage.setItem(MENU_COLLAPSED_KEY, 'on')
    setPhone(false)
    renderSidebar()
    expect(sidebar()).toHaveClass('sidebar-collapsed')
    const links = within(nav()).getAllByRole('link')
    expect(links.map((a) => a.getAttribute('title'))).toEqual(['Painel', 'Partidas', 'Aberturas', 'Treino', 'Dicas', 'Jogar'])
    expect(within(nav()).getByRole('link', { name: 'Dicas' })).toBeInTheDocument()
  })

  it('aberto não põe title nos itens (o texto já aparece)', () => {
    setPhone(false)
    renderSidebar()
    expect(within(nav()).getByRole('link', { name: 'Painel' })).not.toHaveAttribute('title')
  })

  it('no celular não há botão de recolher nem a classe, mesmo com o estado salvo', () => {
    window.localStorage.setItem(MENU_COLLAPSED_KEY, 'on')
    setPhone(true)
    renderSidebar()
    expect(screen.queryByRole('button', { name: /o menu/ })).toBeNull()
    expect(sidebar()).not.toHaveClass('sidebar-collapsed')
  })

  it('localStorage indisponível não quebra', () => {
    const spy = vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('bloqueado')
    })
    const set = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('bloqueado')
    })
    setPhone(false)
    renderSidebar()
    fireEvent.click(toggle())
    expect(sidebar()).toHaveClass('sidebar-collapsed')
    spy.mockRestore()
    set.mockRestore()
  })
})

describe('sequência no rodapé do menu', () => {
  const stats = (streak: unknown) => ({ streak_days: streak, by_day: [], generation: {} })
  const renderWith = (streak: unknown, enabled = true) => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify(stats(streak)), { status: 200, headers: { 'Content-Type': 'application/json' } })))
    render(
      <MemoryRouter initialEntries={['/']}>
        <Sidebar user={{ name: 'alice' }} streakEnabled={enabled} />
      </MemoryRouter>,
    )
  }

  it('mostra os dias seguidos com nome acessível completo', async () => {
    setPhone(false)
    renderWith(4)
    const widget = await screen.findByTitle('Sequência de treino: 4 dias seguidos')
    expect(widget).toHaveTextContent('4 dias seguidos')
    expect(widget).not.toHaveAttribute('aria-label')
    expect(widget.querySelector('[aria-hidden]')).toBeNull()
    expect(widget.textContent).toBe('4 dias seguidos')
  })

  it('relê a sequência quando a rota muda (não fica velha depois de treinar)', async () => {
    setPhone(false)
    let streak = 4
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ streak_days: streak, by_day: [], generation: {} }), { status: 200, headers: { 'Content-Type': 'application/json' } })))
    let go!: ReturnType<typeof useNavigate>
    function Spy() {
      go = useNavigate()
      return null
    }
    render(
      <MemoryRouter initialEntries={['/treino']}>
        <Sidebar user={{ name: 'alice' }} streakEnabled />
        <Spy />
      </MemoryRouter>,
    )
    expect(await screen.findByTitle('Sequência de treino: 4 dias seguidos')).toBeInTheDocument()
    streak = 5
    act(() => void go('/'))
    expect(await screen.findByTitle('Sequência de treino: 5 dias seguidos')).toBeInTheDocument()
  })

  it('relê também quando só a busca muda na mesma página (?view e ?puzzle do Treino)', async () => {
    setPhone(false)
    let streak = 1
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ streak_days: streak, by_day: [], generation: {} }), { status: 200, headers: { 'Content-Type': 'application/json' } })))
    let go!: ReturnType<typeof useNavigate>
    function Spy() {
      go = useNavigate()
      return null
    }
    render(
      <MemoryRouter initialEntries={['/treino']}>
        <Sidebar user={{ name: 'alice' }} streakEnabled />
        <Spy />
      </MemoryRouter>,
    )
    expect(await screen.findByTitle('Sequência de treino: 1 dia seguido')).toBeInTheDocument()
    streak = 2
    act(() => void go('/treino?view=map'))
    expect(await screen.findByTitle('Sequência de treino: 2 dias seguidos')).toBeInTheDocument()
    streak = 3
    act(() => void go('/treino?puzzle=7'))
    expect(await screen.findByTitle('Sequência de treino: 3 dias seguidos')).toBeInTheDocument()
  })

  it('conta as leituras: ?ply, ?fen e ?line não relêem; trocar de rota e ?view/?puzzle em /treino relêem', async () => {
    setPhone(false)
    const fetchMock = vi.fn(async () => new Response(JSON.stringify({ streak_days: 2, by_day: [], generation: {} }), { status: 200, headers: { 'Content-Type': 'application/json' } }))
    vi.stubGlobal('fetch', fetchMock)
    let go!: ReturnType<typeof useNavigate>
    function Spy() {
      go = useNavigate()
      return null
    }
    render(
      <MemoryRouter initialEntries={['/partidas/1?ply=1']}>
        <Sidebar user={{ name: 'alice' }} streakEnabled />
        <Spy />
      </MemoryRouter>,
    )
    await screen.findByTitle('Sequência de treino: 2 dias seguidos')
    const reads = () => fetchMock.mock.calls.length
    expect(reads()).toBe(1)
    for (const to of ['/partidas/1?ply=2', '/partidas/1?ply=3&tab=resumo', '/partidas/1?ply=4']) {
      act(() => void go(to))
      await act(async () => {})
    }
    expect(reads()).toBe(1)
    act(() => void go('/jogar?fen=8%2F8%2F4k3%2F8%2F8%2F8%2F4K3%2F8+w+-+-+0+1'))
    await waitFor(() => expect(reads()).toBe(2))
    for (const to of ['/jogar?line=e2e4', '/jogar?line=e2e4,e7e5', '/jogar?line=e2e4,e7e5&ply=1']) {
      act(() => void go(to))
      await act(async () => {})
    }
    expect(reads()).toBe(2)
    act(() => void go('/treino'))
    await waitFor(() => expect(reads()).toBe(3))
    act(() => void go('/treino?view=map'))
    await waitFor(() => expect(reads()).toBe(4))
    act(() => void go('/treino?puzzle=7'))
    await waitFor(() => expect(reads()).toBe(5))
  })

  it('1 dia usa o singular e 0 diz que não há dia ainda', async () => {
    setPhone(false)
    renderWith(1)
    expect(await screen.findByTitle('Sequência de treino: 1 dia seguido')).toHaveTextContent('1 dia seguido')
    cleanup()
    renderWith(0)
    expect(await screen.findByTitle('Sequência de treino: 0 dias seguidos')).toBeInTheDocument()
  })

  it('sem permissão, no celular ou com resposta sem número, não aparece e nem consulta', async () => {
    setPhone(false)
    renderWith(4, false)
    await act(async () => {})
    expect(document.querySelector('.menu-streak')).toBeNull()
    expect(fetch).not.toHaveBeenCalled()
    cleanup()
    renderWith('x')
    await act(async () => {})
    expect(document.querySelector('.menu-streak')).toBeNull()
    cleanup()
    setPhone(true)
    renderWith(4)
    await act(async () => {})
    expect(document.querySelector('.menu-streak')).toBeNull()
  })
})

describe('sequência no menu dentro do app', () => {
  it('só consulta o treino quando há usuário configurado', async () => {
    setPhone(false)
    const fetchMock = vi.fn(async () => new Response(JSON.stringify({ status: 'ok', username: '' }), { status: 200, headers: { 'Content-Type': 'application/json' } }))
    vi.stubGlobal('fetch', fetchMock)
    render(
      <MemoryRouter initialEntries={['/dicas']}>
        <App />
      </MemoryRouter>,
    )
    await screen.findByText('Sem usuário')
    await act(async () => {})
    const urls = fetchMock.mock.calls.map((call) => String((call as unknown[])[0]))
    expect(urls.some((url) => url.includes('/api/training/stats'))).toBe(false)
  })
})


describe('menu lateral: cartões, ícones e grupos', () => {
  afterEach(() => window.localStorage.clear())

  it('cada item tem um ícone decorativo e o nome em texto; grupos separados por filete', () => {
    setPhone(false)
    renderSidebar()
    for (const link of within(nav()).getAllByRole('link')) {
      const icon = link.querySelector('img.nav-icon')
      expect(icon, link.textContent ?? '').toHaveAttribute('alt', '')
      expect(icon).toHaveAttribute('aria-hidden', 'true')
    }
    expect(nav().querySelectorAll('.nav-separator')).toHaveLength(2)
    expect([...nav().querySelectorAll('.nav-group')].map((group) => group.querySelectorAll('a').length)).toEqual([1, 3, 2])
    expect(within(nav()).getByRole('link', { name: 'Partidas' })).toHaveAttribute('aria-current', 'page')
  })

  it('nada comercial no menu', () => {
    setPhone(false)
    renderSidebar()
    const text = document.querySelector('.sidebar')!.textContent ?? ''
    expect(text).not.toMatch(/Pricing|Preços|desconto|Advento|baixar|novidade/i)
  })

  it('Treino abre as visões ?view=: Hoje, Mapa de treino e Estatísticas, com a atual marcada', () => {
    setPhone(false)
    renderSidebar('/treino?view=map')
    const sub = document.getElementById('nav-training-views')!
    expect(within(sub).getAllByRole('link').map((a) => a.getAttribute('href'))).toEqual(['/treino', '/treino?view=map', '/treino?view=stats'])
    expect(within(sub).getByRole('link', { name: 'Mapa de treino' })).toHaveAttribute('aria-current', 'page')
    expect(within(sub).getByRole('link', { name: 'Hoje' })).not.toHaveAttribute('aria-current')
    expect(within(nav()).getByRole('link', { name: 'Treino' })).toHaveAttribute('aria-current', 'page')
  })

  it('fora do Treino as visões ficam fechadas e a seta abre e fecha, com estado para leitor de tela', () => {
    setPhone(false)
    renderSidebar('/partidas')
    const toggle = screen.getByRole('button', { name: 'Mostrar as visões do treino' })
    expect(toggle).toHaveAttribute('aria-expanded', 'false')
    expect(toggle).not.toHaveAttribute('aria-controls')
    expect(document.getElementById('nav-training-views')).toBeNull()
    fireEvent.click(toggle)
    expect(screen.getByRole('button', { name: 'Esconder as visões do treino' })).toHaveAttribute('aria-expanded', 'true')
    expect(screen.getByRole('button', { name: 'Esconder as visões do treino' })).toHaveAttribute('aria-controls', 'nav-training-views')
    expect(within(nav()).getByRole('link', { name: 'Treino' })).not.toHaveAttribute('aria-describedby')
    expect(within(document.getElementById('nav-training-views')!).getAllByRole('link')).toHaveLength(3)
    fireEvent.click(screen.getByRole('button', { name: 'Esconder as visões do treino' }))
    expect(document.getElementById('nav-training-views')).toBeNull()
  })

  it('recolhido e no celular não há seta nem visões', () => {
    window.localStorage.setItem(MENU_COLLAPSED_KEY, 'on')
    setPhone(false)
    renderSidebar('/treino')
    expect(screen.queryByRole('button', { name: /visões do treino/ })).toBeNull()
    expect(document.getElementById('nav-training-views')).toBeNull()
    cleanup()
    window.localStorage.clear()
    setPhone(true)
    renderSidebar('/treino')
    expect(screen.queryByRole('button', { name: /visões do treino/ })).toBeNull()
  })
})

describe('cartão de sequência: a semana', () => {
  const stats = (by_day: { date: string; reviewed: number; correct: number }[]) => ({ streak_days: 3, by_day, generation: {} })

  it('mostra os sete dias de segunda a domingo, treinados preenchidos e hoje marcado, com texto para leitor de tela', async () => {
    vi.useFakeTimers({ toFake: ['Date'] })
    vi.setSystemTime(new Date(2026, 11, 9, 12))
    setPhone(false)
    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        new Response(
          JSON.stringify(
            stats([
              { date: '2026-12-07', reviewed: 4, correct: 3 },
              { date: '2026-12-08', reviewed: 0, correct: 0 },
              { date: '2026-12-09', reviewed: 2, correct: 1 },
            ]),
          ),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        ),
      ),
    )
    render(
      <MemoryRouter>
        <Sidebar user={{ name: 'alice' }} streakEnabled />
      </MemoryRouter>,
    )
    const week = await screen.findByRole('list', { name: 'Dias treinados nesta semana' })
    const cells = within(week).getAllByRole('listitem')
    expect(cells.map((cell) => cell.querySelector('.menu-week-letter')?.textContent).join('')).toBe('STQQSSD')
    expect(cells.map((cell) => cell.classList.contains('menu-week-trained'))).toEqual([true, false, true, false, false, false, false])
    expect(cells.map((cell) => cell.classList.contains('menu-week-today'))).toEqual([false, false, true, false, false, false, false])
    expect(cells[0]).toHaveTextContent('segunda-feira: treinou')
    expect(cells[1]).toHaveTextContent('terça-feira: não treinou')
    expect(cells[2]).toHaveTextContent('quarta-feira (hoje): treinou')
    expect(cells[3]).toHaveTextContent('quinta-feira: ainda não chegou')
    expect(cells[0].querySelector('.menu-week-box svg')).not.toBeNull()
    expect(cells[1].querySelector('.menu-week-box svg')).toBeNull()
    vi.useRealTimers()
  })
})
