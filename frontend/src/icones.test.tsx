import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { describe, expect, it, vi } from 'vitest'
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
  const variants: LoadingVariant[] = ['lines', 'list', 'table', 'cards', 'review', 'board']

  it.each(variants)('%s: anuncia o texto e esconde as formas', (variant) => {
    const { container } = render(<Loading label="Carregando partidas…" variant={variant} />)
    const status = screen.getByRole('status')
    expect(status).toHaveAttribute('aria-busy', 'true')
    expect(status).toHaveTextContent('Carregando partidas…')
    expect(container.querySelector('.loading-shapes')).toHaveAttribute('aria-hidden', 'true')
    expect(container.querySelectorAll('.skeleton').length).toBeGreaterThan(0)
  })
})

describe('Telas mostram o esqueleto enquanto a API responde', () => {
  it.each([
    ['/partidas', 'Carregando partidas…', 'loading-list'],
    ['/partidas/1', 'Carregando…', 'loading-review'],
    ['/dicas', 'Carregando…', 'loading-cards'],
  ])('%s', async (path, label, cls) => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input)
        if (url === '/api/health')
          return new Response(JSON.stringify({ status: 'ok', username: 'alice' }), {
            headers: { 'Content-Type': 'application/json' },
          })
        return new Promise<Response>(() => {})
      }),
    )
    const { container } = renderApp(path)
    await screen.findAllByText(label)
    expect(container.querySelector(`.${cls}`)).not.toBeNull()
    vi.unstubAllGlobals()
  })
})
