import { act, fireEvent, render, screen, within } from '@testing-library/react'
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
    const button = screen.getByRole('button', { name: /alice/ })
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
