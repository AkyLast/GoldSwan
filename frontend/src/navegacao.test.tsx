import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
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

describe('navegação no computador', () => {
  it('seis itens no menu, usuário sem botão', () => {
    setPhone(false)
    renderSidebar()
    expect(within(nav()).getAllByRole('link').map((a) => a.textContent)).toEqual([
      'Painel', 'Partidas', 'Aberturas', 'Treino', 'Dicas', 'Jogar',
    ])
    expect(screen.queryByRole('button', { name: /alice/ })).toBeNull()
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
    const button = screen.getByRole('button', { name: 'Mais telas e conta: alice' })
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
    const button = screen.getByRole('button', { name: /Mais telas/ })
    fireEvent.click(button)
    fireEvent.click(screen.getByRole('link', { name: 'Dicas' }))
    expect(button).toHaveAttribute('aria-expanded', 'false')
    expect(screen.queryByRole('list', { name: 'Mais telas' })).toBeNull()
  })

  it('o botão fica marcado quando a rota é de um item do menu, e só então', () => {
    setPhone(true)
    renderSidebar('/dicas')
    expect(screen.getByRole('button', { name: /Mais telas/ })).toHaveClass('user-button-active')
    cleanup()
    renderSidebar('/partidas/12')
    expect(screen.getByRole('button', { name: /Mais telas/ })).not.toHaveClass('user-button-active')
    cleanup()
    renderSidebar('/dicas/')
    expect(screen.getByRole('button', { name: /Mais telas/ })).toHaveClass('user-button-active')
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
    expect(widget).toHaveAccessibleName('Sequência de treino: 4 dias seguidos')
    expect(widget).toHaveTextContent('4dias seguidos')
  })

  it('1 dia usa o singular e 0 diz que não há dia ainda', async () => {
    setPhone(false)
    renderWith(1)
    expect(await screen.findByTitle('Sequência de treino: 1 dia seguido')).toHaveTextContent('1dia seguido')
    cleanup()
    renderWith(0)
    expect(await screen.findByTitle('Sequência de treino: nenhum dia ainda')).toBeInTheDocument()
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
