import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { App } from './App'

const json = (data: unknown, status = 200) =>
  new Response(JSON.stringify(data), { status, headers: { 'Content-Type': 'application/json' } })

const HOST_MESSAGE =
  'O endereço usado para abrir o app não está liberado. Acrescente o nome em API_ALLOWED_HOSTS no arquivo .env e reinicie o servidor.'
const ORIGIN_MESSAGE = 'O servidor recusou um pedido vindo de outro site. Abra o app direto pelo endereço dele.'

const forbidden = (code: string, message: string) => json({ error: { code, message } }, 403)

function renderApp(path = '/') {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  )
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('Saúde do servidor: erros de política', () => {
  it.each([
    ['forbidden_host', HOST_MESSAGE],
    ['forbidden_origin', ORIGIN_MESSAGE],
  ])('403 %s mostra "Endereço não permitido" com a mensagem do back', async (code, message) => {
    vi.stubGlobal('fetch', vi.fn(async () => forbidden(code, message)))
    renderApp()
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('Endereço não permitido')
    expect(alert).toHaveTextContent(message)
    expect(screen.queryByText('Servidor fora do ar')).toBeNull()
    expect(document.body.textContent).not.toMatch(/Não foi possível falar com o back-end/)
    expect(screen.getByText('Sem acesso')).toBeInTheDocument()
  })

  it('"Tentar de novo" consulta a saúde outra vez e sai do aviso quando liberado', async () => {
    let allowed = false
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      if (String(input) === '/api/health') {
        return allowed ? json({ status: 'ok', username: null }) : forbidden('forbidden_host', HOST_MESSAGE)
      }
      throw new Error(`Unexpected request: ${String(input)}`)
    })
    vi.stubGlobal('fetch', fetchMock)
    renderApp()
    expect(await screen.findByRole('alert')).toHaveTextContent('Endereço não permitido')
    allowed = true
    fireEvent.click(screen.getByRole('button', { name: 'Tentar de novo' }))
    expect(await screen.findByText('Usuário não configurado')).toBeInTheDocument()
    expect(screen.queryByRole('alert')).toBeNull()
  })

  it('rede caída continua sendo "Servidor fora do ar"', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => Promise.reject(new TypeError('Failed to fetch'))))
    renderApp()
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('Servidor fora do ar')
    expect(alert).toHaveTextContent('Não foi possível falar com o back-end')
    expect(screen.queryByText('Endereço não permitido')).toBeNull()
    expect(screen.getByText('Sem conexão')).toBeInTheDocument()
  })

  it('outro erro HTTP do back (500) também continua "fora do ar", não "não permitido"', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => json({ error: { code: 'internal_error', message: 'Falha interna.' } }, 500)),
    )
    renderApp()
    expect(await screen.findByRole('alert')).toHaveTextContent('Servidor fora do ar')
  })

  it('403 sem o formato de erro do back (proxy) continua "fora do ar"', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response('Forbidden', { status: 403 })))
    renderApp()
    expect(await screen.findByRole('alert')).toHaveTextContent('Servidor fora do ar')
  })

  it('403 de política em outra chamada mostra a mensagem do back no lugar de "não foi possível falar"', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        const path = new URL(String(input), 'http://localhost').pathname
        if (path === '/api/health') return json({ status: 'ok', username: 'alice' })
        return forbidden('forbidden_origin', ORIGIN_MESSAGE)
      }),
    )
    renderApp('/partidas')
    await waitFor(() => expect(screen.getAllByText(ORIGIN_MESSAGE).length).toBeGreaterThan(0))
    expect(document.body.textContent).not.toMatch(/falar com o (back-end|servidor)/)
  })
})
