import { readFileSync } from 'node:fs'
import { act, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { describe, expect, it, vi } from 'vitest'
import { Disclosure } from './components/Disclosure'
import { Icon, ICON_NAMES } from './components/Icon'
import { Loading, type LoadingVariant } from './components/Loading'
import { Sidebar } from './components/Sidebar'
import { renderApp } from './test/revisao'

describe('Icon', () => {
  it('todo ícone é decorativo: aria-hidden, sem foco e com o tamanho pedido', () => {
    for (const name of ICON_NAMES) {
      const { container, unmount } = render(<Icon name={name} size={20} />)
      const svg = container.querySelector('svg')!
      expect(svg).toHaveAttribute('aria-hidden', 'true')
      expect(svg).toHaveAttribute('focusable', 'false')
      expect(svg).toHaveAttribute('width', '20')
      expect(svg).toHaveAttribute('height', '20')
      expect(svg.querySelectorAll('path, circle, rect').length).toBeGreaterThan(0)
      unmount()
    }
  })

  it('usa 18 por padrão e herda a cor do texto', () => {
    const { container } = render(<Icon name="flag" />)
    const svg = container.querySelector('svg')!
    expect(svg).toHaveAttribute('width', '18')
    expect(svg).toHaveAttribute('stroke', 'currentColor')
  })

  it('o menu lateral tem um ícone em cada item e o nome acessível é só o texto', () => {
    render(
      <MemoryRouter>
        <Sidebar user={{ name: 'alice' }} />
      </MemoryRouter>,
    )
    const links = screen.getAllByRole('link')
    expect(links.length).toBe(6)
    for (const link of links) expect(link.querySelector('svg[aria-hidden="true"]')).not.toBeNull()
    expect(screen.getByRole('link', { name: 'Painel' })).toBeInTheDocument()
  })
})

describe('Loading', () => {
  const variants: LoadingVariant[] = ['lines', 'list', 'table', 'cards', 'review', 'board', 'game']

  it.each(variants)('%s: anuncia o texto e esconde as formas', (variant) => {
    const { container } = render(<Loading label="Carregando partidas…" variant={variant} />)
    const status = screen.getByRole('status')
    expect(status).not.toHaveAttribute('aria-busy')
    expect(status).toHaveTextContent('Carregando partidas…')
    const shapes = container.querySelector('.loading-shapes, .game-layout')!
    expect(shapes).toHaveAttribute('aria-hidden', 'true')
    expect(container.querySelectorAll('.skeleton').length).toBeGreaterThan(0)
  })

  it('o esqueleto da partida tem a forma da tela: cartão do tabuleiro com barra e faixa, e três cartões', () => {
    const { container } = render(<Loading label="Carregando a partida…" variant="game" />)
    expect(container.querySelector('.game-layout > .game-board .board-with-eval .skeleton-evalbar')).not.toBeNull()
    expect(container.querySelector('.game-board .skeleton-board')).not.toBeNull()
    expect(container.querySelector('.game-board .skeleton-strip')).not.toBeNull()
    expect(container.querySelectorAll('.game-side > .card')).toHaveLength(3)
  })
})

describe('Disclosure', () => {
  it('começa fechado, abre e fecha com aria-expanded e um chevron', () => {
    const { container } = render(
      <Disclosure summary="Lista completa">
        <p>conteúdo</p>
      </Disclosure>,
    )
    const summary = screen.getByText('Lista completa').closest('summary')!
    const details = container.querySelector('details')!
    expect(summary).toHaveAttribute('aria-expanded', 'false')
    expect(summary.querySelector('svg.disclosure-icon')).toHaveAttribute('aria-hidden', 'true')
    expect(details).not.toHaveAttribute('open')
    act(() => {
      details.open = true
      details.dispatchEvent(new Event('toggle'))
    })
    expect(summary).toHaveAttribute('aria-expanded', 'true')
    expect(details).toHaveAttribute('open')
    act(() => {
      details.open = false
      details.dispatchEvent(new Event('toggle'))
    })
    expect(summary).toHaveAttribute('aria-expanded', 'false')
  })
})

describe('Telas mostram o esqueleto enquanto a API responde', () => {
  function stubApi(healthDelay: boolean) {
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input)
        if (url === '/api/health') {
          if (healthDelay) return new Promise<Response>(() => {})
          return new Response(JSON.stringify({ status: 'ok', username: 'alice' }), {
            headers: { 'Content-Type': 'application/json' },
          })
        }
        return new Promise<Response>(() => {})
      }),
    )
  }

  it.each([
    ['/partidas', 'Carregando partidas…', 'loading-list'],
    ['/partidas/1', 'Carregando a partida…', 'loading-game'],
    ['/dicas', 'Carregando…', 'loading-cards'],
  ])('%s', async (path, label, cls) => {
    stubApi(false)
    const { container } = renderApp(path)
    await screen.findAllByText(label)
    expect(container.querySelector(`.${cls}`)).not.toBeNull()
    vi.unstubAllGlobals()
  })

  it.each([
    ['/partidas', 'loading-list'],
    ['/partidas/1', 'loading-game'],
    ['/aberturas', 'loading-table'],
    ['/treino', 'loading-list'],
    ['/dicas', 'loading-cards'],
    ['/', 'loading-cards'],
  ])('%s: antes de o servidor responder, o esqueleto já tem a forma da página', async (path, cls) => {
    stubApi(true)
    const { container } = renderApp(path)
    await screen.findByRole('status')
    expect(container.querySelector(`main .${cls}`)).not.toBeNull()
    expect(container.querySelector('main .loading-lines')).toBeNull()
    vi.unstubAllGlobals()
  })

  it('o Painel carregando não repete o mesmo aviso e usa esqueleto em todos os cartões', async () => {
    stubApi(false)
    const { container } = renderApp('/')
    await screen.findByText('Carregando as aberturas…')
    const labels = screen.getAllByRole('status').map((node) => node.textContent)
    expect(new Set(labels).size).toBe(labels.length)
    expect(labels).toEqual(expect.arrayContaining(['Carregando o estado da análise…', 'Carregando os erros por fase…', 'Carregando a posição crítica…']))
    expect(container.querySelector('.card .loading-table')).not.toBeNull()
    expect(screen.queryByText('Carregando…', { selector: 'p' })).toBeNull()
  })
})

describe('Disclosure: estilo', () => {
  it('o chevron gira ao abrir e some o marcador padrão', () => {
    const games = readFileSync(`${process.cwd()}/src/styles/games.css`, 'utf8')
    expect(games).toMatch(/\.disclosure\[open\] > summary \.disclosure-icon\s*\{\s*transform:\s*rotate\(90deg\)/)
    expect(games).toMatch(/\.disclosure > summary::-webkit-details-marker\s*\{\s*display:\s*none/)
  })
})
