import { readFileSync } from 'node:fs'
import { act, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { describe, expect, it, vi } from 'vitest'
import { Disclosure } from './components/Disclosure'
import { Icon, ICON_NAMES } from './components/Icon'
import { Loading, LoadingStatus, type LoadingVariant } from './components/Loading'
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
    const regions = screen.getAllByRole('status')
    expect(regions.map((node) => node.textContent)).toEqual(['Carregando…'])
    const shapes = Array.from(container.querySelectorAll('.loading'))
    expect(shapes.length).toBeGreaterThanOrEqual(4)
    for (const shape of shapes) {
      expect(shape).toHaveAttribute('aria-hidden', 'true')
      expect(shape).not.toHaveAttribute('role')
    }
    expect(container.querySelector('.card .loading-table')).not.toBeNull()
    expect(screen.queryByText('Carregando…', { selector: 'p' })).toBeNull()
  })

  it('/partidas/1?tab=resumo: o esqueleto tem a forma do Resumo, sem o gráfico da aba Lance', async () => {
    stubApi(false)
    const { container } = renderApp('/partidas/1?tab=resumo')
    await screen.findAllByText('Carregando a partida…')
    expect(container.querySelector('.loading-game-summary')).not.toBeNull()
    expect(container.querySelector('.loading-game-summary .skeleton-phase')).not.toBeNull()
    expect(container.querySelector('.loading-game-summary .skeleton-chart')).toBeNull()
    vi.unstubAllGlobals()
  })

  it('/partidas/1 sem aba: o esqueleto segue com o gráfico', async () => {
    stubApi(false)
    const { container } = renderApp('/partidas/1')
    await screen.findAllByText('Carregando a partida…')
    expect(container.querySelector('.loading-game-summary')).toBeNull()
    expect(container.querySelector('.loading-game .skeleton-chart')).not.toBeNull()
    vi.unstubAllGlobals()
  })

  it('a região única conta os carregamentos e esvazia quando o último termina', () => {
    const page = (first: boolean, second: boolean) => (
      <LoadingStatus>
        {first && <Loading label="Primeiro" />}
        {second && <Loading label="Segundo" />}
      </LoadingStatus>
    )
    const { rerender } = render(page(true, true))
    expect(screen.getAllByRole('status')).toHaveLength(1)
    expect(screen.getByRole('status')).toHaveTextContent('Carregando…')
    rerender(page(false, true))
    expect(screen.getByRole('status')).toHaveTextContent('Carregando…')
    rerender(page(false, false))
    expect(screen.getByRole('status')).toBeEmptyDOMElement()
  })

  it('fora de uma página (sem a região), o carregamento se anuncia sozinho', () => {
    render(<Loading label="Carregando isolado…" />)
    expect(screen.getByRole('status')).toHaveTextContent('Carregando isolado…')
  })
})

describe('Disclosure: estilo', () => {
  it('o chevron gira ao abrir e some o marcador padrão', () => {
    const games = readFileSync(`${process.cwd()}/src/styles/games.css`, 'utf8')
    expect(games).toMatch(/\.disclosure\[open\] > summary \.disclosure-icon\s*\{\s*transform:\s*rotate\(90deg\)/)
    expect(games).toMatch(/\.disclosure > summary::-webkit-details-marker\s*\{\s*display:\s*none/)
  })
})
