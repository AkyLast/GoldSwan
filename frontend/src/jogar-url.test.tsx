import { render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter, useLocation } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { App } from './App'
import { unavailableBot } from './play/bot'
import { BotsContext } from './play/bots'

vi.mock('react-chessboard', () => ({ Chessboard: () => null }))

let location = ''
function Probe() {
  const current = useLocation()
  location = current.pathname + current.search
  return null
}

function renderApp(path: string) {
  vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ status: 'ok', username: 'alice' }), { headers: { 'Content-Type': 'application/json' } })))
  return render(
    <BotsContext.Provider value={async () => [unavailableBot]}>
      <MemoryRouter initialEntries={[path]}>
        <App />
        <Probe />
      </MemoryRouter>
    </BotsContext.Provider>,
  )
}

afterEach(() => vi.unstubAllGlobals())

describe('Jogar: ?level inválido é normalizado na URL', () => {
  it('nível fora da lista some da URL e o padrão fica selecionado', async () => {
    renderApp('/jogar?mode=bot&level=999&color=black')
    await waitFor(() => expect(location).toBe('/jogar?mode=bot&color=black'))
    const group = await screen.findByRole('group', { name: 'Nível do bot' })
    expect(within(group).getByRole('radio', { name: 'Nível aprox. 800' })).toBeChecked()
  })

  it('texto qualquer, vazio ou com zeros à frente também sai', async () => {
    for (const bad of ['abc', '', '0800', '1500.5']) {
      const view = renderApp(`/jogar?mode=bot&level=${bad}`)
      await waitFor(() => expect(location).toBe('/jogar?mode=bot'))
      view.unmount()
    }
  })

  it('level repetido vira um só: o válido fica e o padrão é omitido', async () => {
    renderApp('/jogar?mode=bot&level=1500&level=999')
    await waitFor(() => expect(location).toBe('/jogar?mode=bot&level=1500'))
    expect(await screen.findByRole('radio', { name: 'Nível aprox. 1500' })).toBeChecked()
  })

  it('o padrão explícito (level=800) também sai da URL; os outros parâmetros ficam', async () => {
    renderApp('/jogar?mode=bot&level=800&color=black')
    await waitFor(() => expect(location).toBe('/jogar?mode=bot&color=black'))
    expect(await screen.findByRole('radio', { name: 'Nível aprox. 800' })).toBeChecked()
  })

  it('nível válido diferente do padrão e "max" não são reescritos', async () => {
    for (const good of ['1500', 'max']) {
      const view = renderApp(`/jogar?mode=bot&level=${good}`)
      await screen.findByRole('group', { name: 'Nível do bot' })
      expect(location).toBe(`/jogar?mode=bot&level=${good}`)
      view.unmount()
    }
  })
})

describe('Jogar: ?color e ?mode inválidos ou repetidos também são normalizados', () => {
  it.each([
    ['cor desconhecida', '/jogar?mode=bot&color=green&level=1500', '/jogar?mode=bot&level=1500'],
    ['cor repetida, a primeira vale', '/jogar?mode=bot&color=black&color=random', '/jogar?mode=bot&color=black'],
    ['cor repetida igual', '/jogar?mode=bot&color=black&color=black', '/jogar?mode=bot&color=black'],
    ['cor padrão explícita', '/jogar?mode=bot&color=white&level=1500', '/jogar?mode=bot&level=1500'],
    ['cor vazia', '/jogar?mode=bot&color=', '/jogar?mode=bot'],
    ['modo desconhecido', '/jogar?mode=xyz&line=e2e4', '/jogar?line=e2e4'],
    ['modo padrão explícito', '/jogar?mode=free&line=e2e4', '/jogar?line=e2e4'],
    ['modo repetido', '/jogar?mode=bot&mode=free&color=black', '/jogar?color=black&mode=bot'],
    ['tudo junto', '/jogar?mode=bot&mode=bot&level=999&color=x&line=e2e4', '/jogar?line=e2e4&mode=bot'],
  ])('%s', async (_name, from, to) => {
    renderApp(from)
    await waitFor(() => expect(location).toBe(to))
  })

  it('valores válidos não são reescritos nem reordenados', async () => {
    renderApp('/jogar?color=random&mode=bot&level=1500&clock=3%2B2')
    await screen.findByRole('group', { name: 'Nível do bot' })
    expect(location).toBe('/jogar?color=random&mode=bot&level=1500&clock=3%2B2')
  })
})
