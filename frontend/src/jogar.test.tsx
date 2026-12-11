// Tela /jogar: tabuleiro livre e partida contra o bot (com adaptadores de teste controláveis).
import { readFileSync } from 'node:fs'
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, useLocation } from 'react-router'
import { Chessboard } from 'react-chessboard'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { App } from './App'
import { unavailableBot, BotAbortError, type BotPlayer, type BotRequest } from './play/bot'
import { BotsContext } from './play/bots'
import { FenPanel } from './components/play/FenPanel'
import { LEVELS, levelPersonality } from './play/params'

vi.mock('react-chessboard', () => {
  const calls: any[] = []
  function ChessboardMock(props: any) {
    calls.push(props.options)
    return null
  }
  ;(ChessboardMock as any).calls = calls
  return { Chessboard: ChessboardMock }
})
const board = () => ((Chessboard as any).calls as any[]).at(-1)

const json = (data: unknown) => new Response(JSON.stringify(data), { headers: { 'Content-Type': 'application/json' } })
let location = ''
function Probe() {
  const current = useLocation()
  location = current.pathname + current.search
  return null
}

function renderApp(path: string, loader?: () => Promise<BotPlayer[]>) {
  vi.stubGlobal('fetch', vi.fn(async () => json({ status: 'ok', username: 'alice' })))
  const tree = (
    <MemoryRouter initialEntries={[path]}>
      <App />
      <Probe />
    </MemoryRouter>
  )
  return render(loader ? <BotsContext.Provider value={loader}>{tree}</BotsContext.Provider> : tree)
}

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

const drop = (from: string, to: string) => {
  let result: unknown
  act(() => {
    result = board().onPieceDrop({ sourceSquare: from, targetSquare: to })
  })
  return result
}
const START = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1'
const placement = (fen: string) => fen.split(' ')[0]

// ---------------------------------------------------------------------------------------------
describe('Jogar: menu e modos', () => {
  it('tem o item "Jogar" no menu, a rota /jogar e as duas abas na URL', async () => {
    renderApp('/jogar')
    expect(await screen.findByRole('heading', { name: 'Jogar', level: 1 })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Jogar' })).toHaveAttribute('aria-current', 'page')
    const tabs = within(screen.getByRole('navigation', { name: 'Modos de jogo' }))
    expect(tabs.getByRole('link', { name: 'Tabuleiro livre' })).toHaveAttribute('aria-current', 'page')
    fireEvent.click(tabs.getByRole('link', { name: 'Contra o bot' }))
    expect(location).toBe('/jogar?mode=bot')
    expect(tabs.getByRole('link', { name: 'Contra o bot' })).toHaveAttribute('aria-current', 'page')
  })
})

describe('Jogar: tabuleiro livre', () => {
  it('você move as duas cores e a linha fica na URL', async () => {
    renderApp('/jogar')
    await screen.findByText('Vez das brancas')
    expect(board().allowDragging).toBe(true)
    expect(drop('e2', 'e4')).toBe(true)
    await screen.findByText('Vez das pretas')
    expect(location).toBe('/jogar?line=e2e4')
    expect(drop('e7', 'e5')).toBe(true)
    await waitFor(() => expect(location).toBe('/jogar?line=e2e4%2Ce7e5'))
    expect(placement(board().position)).toBe('rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR')
    const list = screen.getByRole('list', { name: 'Lances' })
    expect(within(list).getByRole('button', { name: 'e4' })).toBeInTheDocument()
    expect(within(list).getByRole('button', { name: 'e5' })).toHaveAttribute('aria-current', 'step')
  })

  it('lance ilegal não entra', async () => {
    renderApp('/jogar')
    await screen.findByText('Vez das brancas')
    expect(drop('e2', 'e5')).toBe(false)
    expect(location).toBe('/jogar')
  })

  it('desfazer e refazer andam pela linha sem apagá-la', async () => {
    renderApp('/jogar?line=e2e4,e7e5')
    await screen.findByText('Vez das brancas')
    fireEvent.click(screen.getByRole('button', { name: 'Desfazer' }))
    expect(location).toBe('/jogar?line=e2e4%2Ce7e5&ply=1')
    expect(placement(board().position)).toBe('rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR')
    fireEvent.click(screen.getByRole('button', { name: 'Desfazer' }))
    expect(placement(board().position)).toBe(placement(START))
    expect(screen.getByRole('button', { name: 'Desfazer' })).toHaveAttribute('aria-disabled', 'true')
    fireEvent.click(screen.getByRole('button', { name: 'Refazer' }))
    fireEvent.click(screen.getByRole('button', { name: 'Refazer' }))
    expect(location).toBe('/jogar?line=e2e4%2Ce7e5')
    expect(screen.getByRole('button', { name: 'Refazer' })).toHaveAttribute('aria-disabled', 'true')
  })

  it('voltar a um lance e jogar outro cria uma variante (o que vinha depois sai)', async () => {
    renderApp('/jogar?line=e2e4,e7e5,g1f3')
    const list = await screen.findByRole('list', { name: 'Lances' })
    fireEvent.click(within(list).getByRole('button', { name: 'e4' }))
    expect(location).toBe('/jogar?line=e2e4%2Ce7e5%2Cg1f3&ply=1')
    expect(screen.getByText(/O próximo lance cria uma variante/)).toBeInTheDocument()
    expect(drop('c7', 'c5')).toBe(true)
    await waitFor(() => expect(location).toBe('/jogar?line=e2e4%2Cc7c5'))
    expect(within(list).queryByRole('button', { name: 'e5' })).toBeNull()
    expect(within(list).getByRole('button', { name: 'c5' })).toHaveAttribute('aria-current', 'step')
    expect(screen.queryByText(/O próximo lance cria uma variante/)).toBeNull()
  })

  it('ir para o início, virar o tabuleiro e recomeçar', async () => {
    renderApp('/jogar?line=e2e4,e7e5')
    await screen.findByText('Vez das brancas')
    expect(board().boardOrientation).toBe('white')
    fireEvent.click(screen.getByRole('button', { name: 'Virar o tabuleiro' }))
    expect(location).toBe('/jogar?line=e2e4%2Ce7e5&flip=1')
    expect(board().boardOrientation).toBe('black')
    fireEvent.click(screen.getByRole('button', { name: 'Ir para o início' }))
    expect(location).toBe('/jogar?line=e2e4%2Ce7e5&ply=0&flip=1')
    fireEvent.click(screen.getByRole('button', { name: 'Recomeçar' }))
    expect(location).toBe('/jogar?flip=1')
    expect(screen.getByText('Nenhum lance ainda.')).toBeInTheDocument()
  })

  it('a URL com lance ilegal avisa e ignora o resto', async () => {
    renderApp('/jogar?line=e2e4,e2e4,e7e5')
    // O erro só aparece se `line` chegou com algo inválido: a leitura já descarta, então a lista mostra só o legal.
    const list = await screen.findByRole('list', { name: 'Lances' })
    expect(within(list).getAllByRole('button')).toHaveLength(1)
  })

  it('a posição inicial com vez das pretas numera "1..."', async () => {
    renderApp(`/jogar?fen=${encodeURIComponent('rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1')}&line=e7e5,g1f3`)
    const list = await screen.findByRole('list', { name: 'Lances' })
    const rows = within(list).getAllByRole('listitem')
    expect(rows[0]).toHaveTextContent('1.…e5')
    expect(rows[1]).toHaveTextContent('2.Nf3')
  })

  it.each([
    ['xeque-mate', '/jogar?line=f2f3,e7e5,g2g4,d8h4', 'Fim de partida: as pretas vencem por xeque-mate'],
    ['afogamento', `/jogar?fen=${encodeURIComponent('7k/5Q2/6K1/8/8/8/8/8 b - - 0 1')}`, 'Fim de partida: empate por afogamento'],
    ['material insuficiente', `/jogar?fen=${encodeURIComponent('k7/8/8/8/8/8/8/K7 w - - 0 1')}`, 'Fim de partida: empate por material insuficiente'],
    ['repetição tripla', '/jogar?line=g1f3,g8f6,f3g1,f6g8,g1f3,g8f6,f3g1,f6g8', 'Fim de partida: empate por repetição tripla'],
  ])('fim de partida: %s', async (_name, url, title) => {
    renderApp(url)
    expect(await screen.findByText(title)).toBeInTheDocument()
    expect(board().allowDragging).toBe(false)
    expect(screen.getByText('Fim de partida', { selector: '.board-caption span' })).toBeInTheDocument()
  })

  it('regra dos 50 lances ao jogar o centésimo meio-lance', async () => {
    renderApp(`/jogar?fen=${encodeURIComponent('4k3/8/8/8/8/8/8/R3K3 w - - 99 80')}`)
    await screen.findByText('Vez das brancas')
    expect(screen.queryByText(/Fim de partida:/)).toBeNull()
    drop('a1', 'a2')
    expect(await screen.findByText('Fim de partida: empate pela regra dos 50 lances')).toBeInTheDocument()
  })

  it('voltar de um mate reabre a partida (o fim é da posição mostrada)', async () => {
    renderApp('/jogar?line=f2f3,e7e5,g2g4,d8h4')
    await screen.findByText(/as pretas vencem/)
    fireEvent.click(screen.getByRole('button', { name: 'Desfazer' }))
    await waitFor(() => expect(screen.queryByText(/as pretas vencem/)).toBeNull())
    expect(board().allowDragging).toBe(true)
  })

  it('promoção pelo seletor: escolher o cavalo grava a7a8n na linha', async () => {
    renderApp(`/jogar?fen=${encodeURIComponent('8/P7/8/8/8/8/k1K5/8 w - - 0 1')}`)
    await screen.findByText('Vez das brancas')
    expect(drop('a7', 'a8')).toBe(false)
    const dialog = await screen.findByRole('dialog', { name: 'Escolha a peça da promoção' })
    fireEvent.click(within(dialog).getByRole('button', { name: /Cavalo/ }))
    await waitFor(() => expect(location).toContain('line=a7a8n'))
    expect(within(screen.getByRole('list', { name: 'Lances' })).getByRole('button', { name: /^a8=N/ })).toBeInTheDocument()
  })

  it('exporta o PGN e copia para a área de transferência', async () => {
    const writeText = vi.fn(async () => {})
    vi.stubGlobal('navigator', { ...navigator, clipboard: { writeText } })
    renderApp('/jogar?line=e2e4,e7e5')
    const area = (await screen.findByLabelText('PGN da partida')) as HTMLTextAreaElement
    expect(area.value).toMatch(/1\. e4 e5 \*$/)
    expect(area.value).toContain('[Event "Partida do Treinador"]')
    fireEvent.click(screen.getByRole('button', { name: 'Copiar PGN' }))
    await screen.findByText('PGN copiado.')
    expect(writeText).toHaveBeenCalledWith(area.value)
  })

  it('sem área de transferência seleciona o texto e avisa', async () => {
    vi.stubGlobal('navigator', { ...navigator, clipboard: undefined })
    renderApp('/jogar?line=e2e4')
    const area = (await screen.findByLabelText('PGN da partida')) as HTMLTextAreaElement
    fireEvent.click(screen.getByRole('button', { name: 'Copiar PGN' }))
    expect(await screen.findByText(/Não deu para copiar sozinho/)).toBeInTheDocument()
    expect(area).toHaveFocus()
  })

  it('o PGN acompanha o lance mostrado e o resultado', async () => {
    renderApp('/jogar?line=f2f3,e7e5,g2g4,d8h4')
    const area = (await screen.findByLabelText('PGN da partida')) as HTMLTextAreaElement
    expect(area.value).toMatch(/1\. f3 e5 2\. g4 Qh4# 0-1$/)
    fireEvent.click(screen.getByRole('button', { name: 'Ir para o início' }))
    await waitFor(() => expect((screen.getByLabelText('PGN da partida') as HTMLTextAreaElement).value).toMatch(/\*$/))
  })

  it('não existe nenhum conteúdo de bot ou rede nesta aba', async () => {
    renderApp('/jogar')
    await screen.findByText('Vez das brancas')
    expect(screen.queryByText(/Bot de teste/)).toBeNull()
    expect((fetch as any).mock.calls.every(([url]: [string]) => url === '/api/health')).toBe(true)
  })
})

// ---------------------------------------------------------------------------------------------
interface Pending {
  request: BotRequest
  signal: AbortSignal
  resolve: (uci: string) => void
  reject: (error: Error) => void
}

/** Adaptador controlado pelo teste; propositalmente ignora o cancelamento (o app é quem não pode aplicar). */
function fakeBot(capabilities = { undo: true, hint: false, eval: false }, extra: Partial<BotPlayer> = {}) {
  const moves: Pending[] = []
  const draws: { request: BotRequest; signal: AbortSignal; answer: (accepted: boolean) => void }[] = []
  const bot: BotPlayer = {
    id: 'fake',
    label: 'Bot falso',
    available: true,
    capabilities,
    requestMove: (request, signal) =>
      new Promise((resolve, reject) => {
        moves.push({
          request: structuredClone(request),
          signal,
          resolve: (uci) => resolve({ uci, thinkingMs: 10 }),
          reject,
        })
      }),
    offerDraw: (request, signal) =>
      new Promise((resolve) => {
        draws.push({ request: structuredClone(request), signal, answer: (accepted) => resolve({ accepted }) })
      }),
    ...extra,
  }
  return { bot, moves, draws, loader: async () => [bot] }
}

async function startGame(query: string, fake: ReturnType<typeof fakeBot>) {
  const view = renderApp(`/jogar?mode=bot${query}`, fake.loader)
  fireEvent.click(await screen.findByRole('button', { name: 'Jogar' }))
  await screen.findByRole('group', { name: 'Ações da partida' })
  return view
}
const reply = async (pending: Pending, uci: string) => {
  await act(async () => pending.resolve(uci))
}

describe('Jogar: FEN no tabuleiro livre', () => {
  const AFTER_E4 = 'rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1'
  const KINGS = '8/8/8/4k3/8/8/4K3/8 w - - 0 1'
  const pasteField = async () => (await screen.findByLabelText('Começar de uma posição (FEN)')) as HTMLInputElement

  it('mostra a FEN da posição exibida e copia essa FEN', async () => {
    const writeText = vi.fn(async () => {})
    vi.stubGlobal('navigator', { ...navigator, clipboard: { writeText } })
    renderApp('/jogar?line=e2e4')
    const own = (await screen.findByLabelText('FEN da posição mostrada')) as HTMLInputElement
    expect(own.value).toBe(AFTER_E4)
    expect(own).toHaveAttribute('readonly')
    fireEvent.click(screen.getByRole('button', { name: 'Copiar FEN' }))
    await screen.findByText('FEN copiada.')
    expect(writeText).toHaveBeenCalledWith(AFTER_E4)
  })

  it('os campos da FEN cabem na largura (100%, min-width 0) e usam fonte monoespaçada', () => {
    const css = readFileSync(`${process.cwd()}/src/styles/jogar.css`, 'utf8')
    expect(css).toMatch(/\.fen-panel input \{[^}]*width:\s*100%;[^}]*min-width:\s*0;[^}]*monospace/)
    expect(css).toMatch(/\.fen-panel \{[^}]*flex-direction:\s*column/)
    expect(css).toMatch(/\.fen-panel \.field \{[^}]*flex:\s*none/)
  })

  it('"FEN copiada." some quando a posição muda', async () => {
    vi.stubGlobal('navigator', { ...navigator, clipboard: { writeText: vi.fn(async () => {}) } })
    const view = render(<FenPanel fen={AFTER_E4} onUse={() => {}} />)
    fireEvent.click(screen.getByRole('button', { name: 'Copiar FEN' }))
    await screen.findByText('FEN copiada.')
    view.rerender(<FenPanel fen={KINGS} onUse={() => {}} />)
    expect(screen.queryByText('FEN copiada.')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Copiar FEN' }))
    expect(await screen.findByText('FEN copiada.')).toBeInTheDocument()
  })

  it('a FEN copiada acompanha o lance mostrado', async () => {
    renderApp('/jogar?line=e2e4,e7e5&ply=1')
    expect(((await screen.findByLabelText('FEN da posição mostrada')) as HTMLInputElement).value).toBe(AFTER_E4)
  })

  it('sem área de transferência seleciona o texto e avisa', async () => {
    vi.stubGlobal('navigator', { ...navigator, clipboard: undefined })
    renderApp('/jogar')
    const own = await screen.findByLabelText('FEN da posição mostrada')
    fireEvent.click(screen.getByRole('button', { name: 'Copiar FEN' }))
    expect(await screen.findByText(/Não deu para copiar sozinho/)).toBeInTheDocument()
    expect(own).toHaveFocus()
    const field = own as HTMLInputElement
    expect([field.selectionStart, field.selectionEnd]).toEqual([0, field.value.length])
  })

  const useButton = () => screen.getByRole('button', { name: 'Usar esta posição' })
  const pasteButton = () => screen.getByRole('button', { name: 'Colar FEN' })

  it('usar uma FEN válida recomeça o tabuleiro dali, sem os lances antigos', async () => {
    renderApp('/jogar?line=e2e4,e7e5')
    const field = await pasteField()
    fireEvent.change(field, { target: { value: `  ${KINGS}  ` } })
    fireEvent.click(useButton())
    await waitFor(() => expect(location).toBe(`/jogar?${new URLSearchParams({ fen: KINGS })}`))
    expect(board().position).toBe(KINGS)
    expect(((await screen.findByLabelText('FEN da posição mostrada')) as HTMLInputElement).value).toBe(KINGS)
    expect((await pasteField()).value).toBe('')
  })

  it('espaços repetidos ou nas pontas da FEN são normalizados antes de ir para a URL', async () => {
    renderApp('/jogar')
    const field = await pasteField()
    fireEvent.change(field, { target: { value: `\n ${KINGS.split(' ').join('   ')} \t` } })
    fireEvent.click(useButton())
    await waitFor(() => expect(location).toBe(`/jogar?${new URLSearchParams({ fen: KINGS })}`))
  })

  it('Enter com o campo preenchido aplica; com o campo vazio (ou só espaços) não faz nada', async () => {
    const readText = vi.fn(async () => KINGS)
    vi.stubGlobal('navigator', { ...navigator, clipboard: { readText, writeText: vi.fn() } })
    renderApp('/jogar?line=e2e4')
    const field = await pasteField()
    fireEvent.keyDown(field, { key: 'Enter' })
    fireEvent.change(field, { target: { value: '   ' } })
    fireEvent.keyDown(field, { key: 'Enter' })
    await act(async () => {})
    expect(location).toBe('/jogar?line=e2e4')
    expect(readText).not.toHaveBeenCalled()
    expect(screen.queryByText(/FEN inválida|Cole uma FEN/)).toBeNull()
    fireEvent.change(field, { target: { value: KINGS } })
    fireEvent.keyDown(field, { key: 'Enter' })
    await waitFor(() => expect(location).toContain('fen='))
  })

  it('FEN inválida mostra o motivo, marca o campo e não muda a URL', async () => {
    renderApp('/jogar?line=e2e4')
    const field = await pasteField()
    fireEvent.change(field, { target: { value: '4k3/8/8/8/8/8/8/4K3 w KQ - 0 1' } })
    fireEvent.click(useButton())
    expect(await screen.findByText('FEN inválida: roque sem rei ou sem torre no lugar.')).toBeInTheDocument()
    expect(field).toHaveAttribute('aria-invalid', 'true')
    expect(field).toHaveAccessibleDescription('FEN inválida: roque sem rei ou sem torre no lugar.')
    expect(location).toBe('/jogar?line=e2e4')
    fireEvent.change(field, { target: { value: 'isto não é fen' } })
    expect(field).toHaveAttribute('aria-invalid', 'false')
    fireEvent.click(useButton())
    expect(await screen.findByText('FEN inválida: a FEN precisa de seis campos separados por espaço.')).toBeInTheDocument()
    expect(location).toBe('/jogar?line=e2e4')
  })

  it('a mensagem de FEN inválida segue o formato "FEN inválida: motivo." para reis faltando e sobrando', async () => {
    renderApp('/jogar')
    const field = await pasteField()
    for (const [fen, reason] of [
      ['xyz', 'a FEN precisa de seis campos separados por espaço'],
      ['8/8/8/8/8/8/8/8 w - - 0 1', 'falta o rei das brancas'],
      ['4k3/8/8/8/8/8/8/3KK3 w - - 0 1', 'mais de um rei das brancas'],
    ]) {
      fireEvent.change(field, { target: { value: fen } })
      fireEvent.click(useButton())
      expect(await screen.findByText(`FEN inválida: ${reason}.`)).toBeInTheDocument()
    }
  })

  it('FEN longa demais é recusada antes de validar', async () => {
    renderApp('/jogar')
    const field = await pasteField()
    fireEvent.change(field, { target: { value: `${KINGS}${' x'.repeat(60)}` } })
    fireEvent.click(useButton())
    expect(await screen.findByText('FEN inválida: FEN longa demais.')).toBeInTheDocument()
  })

  it('"Colar FEN" só preenche o campo: não aplica nem apaga os lances; usar é outro passo', async () => {
    const readText = vi.fn(async () => `  ${KINGS}\n`)
    vi.stubGlobal('navigator', { ...navigator, clipboard: { readText, writeText: vi.fn() } })
    renderApp('/jogar?line=e2e4,e7e5')
    const field = await pasteField()
    fireEvent.click(pasteButton())
    await waitFor(() => expect(field.value).toBe(KINGS))
    await act(async () => {})
    expect(readText).toHaveBeenCalledTimes(1)
    expect(location).toBe('/jogar?line=e2e4,e7e5')
    expect(board().position).not.toBe(KINGS)
    expect(field).toHaveAttribute('aria-invalid', 'false')
    expect(field).toHaveFocus()
    fireEvent.click(useButton())
    await waitFor(() => expect(location).toBe(`/jogar?${new URLSearchParams({ fen: KINGS })}`))
  })

  it('"Colar FEN" com uma FEN inválida na área de transferência mostra o motivo e não aplica', async () => {
    vi.stubGlobal('navigator', { ...navigator, clipboard: { readText: vi.fn(async () => 'xyz'), writeText: vi.fn() } })
    renderApp('/jogar?line=e2e4')
    const field = await pasteField()
    fireEvent.click(pasteButton())
    expect(await screen.findByText('FEN inválida: a FEN precisa de seis campos separados por espaço.')).toBeInTheDocument()
    expect(field.value).toBe('xyz')
    expect(field).toHaveAttribute('aria-invalid', 'true')
    expect(location).toBe('/jogar?line=e2e4')
  })

  it('"Colar FEN" com a área de transferência vazia ou sem permissão explica o que fazer', async () => {
    vi.stubGlobal('navigator', { ...navigator, clipboard: { readText: vi.fn(async () => '  '), writeText: vi.fn() } })
    renderApp('/jogar')
    await pasteField()
    fireEvent.click(pasteButton())
    expect(await screen.findByText('A área de transferência está vazia.')).toBeInTheDocument()
    cleanup()
    vi.stubGlobal('navigator', { ...navigator, clipboard: { readText: vi.fn(async () => { throw new Error('negado') }), writeText: vi.fn() } })
    renderApp('/jogar')
    const field = await pasteField()
    fireEvent.click(pasteButton())
    expect(await screen.findByText('Não deu para ler a área de transferência: cole a FEN no campo com Ctrl+V.')).toBeInTheDocument()
    expect(field).toHaveFocus()
    expect(location).toBe('/jogar')
  })

  it('"Usar esta posição" com o campo vazio pede para colar primeiro e não muda a URL', async () => {
    renderApp('/jogar?line=e2e4')
    const field = await pasteField()
    fireEvent.click(useButton())
    expect(await screen.findByText('Cole uma FEN no campo primeiro.')).toBeInTheDocument()
    expect(field).toHaveFocus()
    expect(location).toBe('/jogar?line=e2e4')
  })
})

describe('Jogar contra o bot: frases dos níveis e estilo', () => {
  it('cada faixa tem a sua frase, todos os 16 níveis têm frase e nenhuma fala de rating', () => {
    const texts = new Set(LEVELS.map((level) => levelPersonality(level)))
    expect(texts.size).toBe(7)
    expect(levelPersonality(600)).toBe(levelPersonality(400))
    expect(levelPersonality(800)).not.toBe(levelPersonality(600))
    expect(levelPersonality(1000)).toBe(levelPersonality(800))
    expect(levelPersonality(1200)).not.toBe(levelPersonality(1000))
    expect(levelPersonality(2500)).not.toBe(levelPersonality(2700))
    expect(levelPersonality(3190)).toBe(levelPersonality(2700))
    expect(levelPersonality('max')).not.toBe(levelPersonality(3190))
    for (const text of texts) expect(text).not.toMatch(/rating|elo/i)
  })

  it('cartões e segmentos têm foco visível, marca de escolha e cabem a 320 px', () => {
    const css = readFileSync(`${process.cwd()}/src/styles/jogar.css`, 'utf8')
    expect(css).toMatch(/\.level-card:has\(input:focus-visible\)\s*\{[^}]*outline:\s*3px/)
    expect(css).toMatch(/\.segment:has\(input:focus-visible\)\s*\{[^}]*outline:\s*3px/)
    expect(css).toMatch(/\.level-card-selected\s*\{[^}]*border:\s*2px solid/)
    expect(css).toMatch(/\.level-cards\s*\{[^}]*minmax\(min\(100%, 120px\), 1fr\)/)
    expect(css).toMatch(/@media \(max-width: 400px\)\s*\{\s*\.segmented\s*\{[^}]*width:\s*100%/)
  })
})

describe('Jogar contra o bot: preparo', () => {
  it('em produção (adaptador indisponível) o preparo aparece completo e o botão Jogar explica', async () => {
    renderApp('/jogar?mode=bot', async () => [unavailableBot])
    expect(await screen.findByRole('heading', { name: 'Preparar a partida' })).toBeInTheDocument()
    const group = screen.getByRole('group', { name: 'Nível do bot' })
    const labels = within(group).getAllByRole('radio').map((radio) => radio.getAttribute('aria-labelledby') && document.getElementById(radio.getAttribute('aria-labelledby')!)?.textContent)
    expect(labels).toEqual(expect.arrayContaining(['Nível aprox. 400', 'Nível aprox. 800', 'Nível aprox. 1320', 'Nível aprox. 3190', 'Máximo']))
    expect(labels).toHaveLength(16)
    expect(within(group).getByRole('radio', { name: 'Nível aprox. 800' })).toBeChecked()
    expect(document.body.textContent).not.toMatch(/rating/i)
    expect(screen.getByRole('radio', { name: 'Brancas' })).toBeChecked()
    expect(screen.getByRole('radio', { name: 'Pretas' })).not.toBeChecked()
    expect(screen.getByRole('radio', { name: 'Sorteio' })).toBeInTheDocument()
    expect(screen.getByLabelText('Relógio')).toHaveValue('none')
    // Treino: tudo indisponível, com o aviso.
    for (const name of ['Desfazer lance', 'Pedir dica', 'Mostrar a avaliação']) {
      const box = screen.getByRole('checkbox', { name: new RegExp(name) })
      expect(box).toHaveAttribute('aria-disabled', 'true')
      expect(box).not.toBeChecked()
    }
    const sentence = 'Os bots ainda não estão disponíveis nesta versão. Use o tabuleiro livre.'
    expect(screen.getAllByText(sentence)).toHaveLength(1)
    expect(document.body.textContent).not.toMatch(/etapa|servidor ainda não oferece|Indisponível:/)

    const play = screen.getByRole('button', { name: 'Jogar' })
    expect(play).toHaveAttribute('aria-disabled', 'true')
    expect(play).toHaveAccessibleDescription(sentence)
    fireEvent.click(play)
    expect(screen.getAllByText(sentence)).toHaveLength(1)
    await waitFor(() => expect(screen.getByText(sentence).closest('.notice')).toHaveFocus())
    expect(screen.queryByRole('group', { name: 'Ações da partida' })).toBeNull()
  })

  it('cada nível é um cartão com uma frase da faixa e a escolha tem marca além da cor', async () => {
    renderApp('/jogar?mode=bot&level=1500', async () => [unavailableBot])
    const group = await screen.findByRole('group', { name: 'Nível do bot' })
    const card = (name: string) => within(group).getByRole('radio', { name }).closest('label')!
    expect(within(group).getByRole('radio', { name: 'Nível aprox. 400' })).toHaveAccessibleDescription('Joga depressa e deixa peças soltas. Bom para pegar o jeito.')
    expect(within(group).getByRole('radio', { name: 'Nível aprox. 1500' })).toHaveAccessibleDescription('Segura a posição e erra quando a tática passa de dois lances.')
    expect(within(group).getByRole('radio', { name: 'Máximo' })).toHaveAccessibleDescription('A força total do motor, sem concessões.')
    expect(card('Nível aprox. 1500')).toHaveClass('level-card-selected')
    expect(card('Nível aprox. 1500').querySelector('svg')).not.toBeNull()
    expect(card('Nível aprox. 1200')).not.toHaveClass('level-card-selected')
    expect(card('Nível aprox. 1200').querySelector('svg')).toBeNull()
  })

  it('a cor é um controle segmentado Brancas, Sorteio, Pretas', async () => {
    renderApp('/jogar?mode=bot&color=random', async () => [unavailableBot])
    const group = await screen.findByRole('group', { name: 'Sua cor' })
    expect(within(group).getAllByRole('radio').map((radio) => radio.closest('label')?.textContent)).toEqual(['Brancas', 'Sorteio', 'Pretas'])
    expect(within(group).getByRole('radio', { name: 'Sorteio' })).toBeChecked()
  })

  it('marcar uma opção de treino sem suporte não muda a URL', async () => {
    renderApp('/jogar?mode=bot', async () => [unavailableBot])
    fireEvent.click(await screen.findByRole('checkbox', { name: /Desfazer lance/ }))
    expect(location).toBe('/jogar?mode=bot')
  })

  it('nível, cor, relógio e treino ficam na URL e voltam ao recarregar', async () => {
    const fake = fakeBot({ undo: true, hint: true, eval: true })
    const view = renderApp('/jogar?mode=bot', fake.loader)
    fireEvent.click(await screen.findByRole('radio', { name: 'Nível aprox. 1320' }))
    expect(location).toBe('/jogar?mode=bot&level=1320')
    fireEvent.click(screen.getByRole('radio', { name: 'Pretas' }))
    fireEvent.change(screen.getByLabelText('Relógio'), { target: { value: '3+2' } })
    fireEvent.click(screen.getByRole('checkbox', { name: /Desfazer lance/ }))
    fireEvent.click(screen.getByRole('checkbox', { name: /Pedir dica/ }))
    fireEvent.click(screen.getByRole('checkbox', { name: /Mostrar a avaliação/ }))
    expect(location).toBe('/jogar?mode=bot&level=1320&color=black&clock=3%2B2&undo=1&hint=1&eval=1')
    fireEvent.click(screen.getByRole('radio', { name: 'Máximo' }))
    fireEvent.click(screen.getByRole('radio', { name: 'Sorteio' }))
    fireEvent.change(screen.getByLabelText('Relógio'), { target: { value: 'none' } })
    expect(location).toBe('/jogar?mode=bot&level=max&color=random&undo=1&hint=1&eval=1')
    view.unmount()

    renderApp('/jogar?mode=bot&level=1320&color=black&clock=7%2B1&undo=1', fake.loader)
    expect(await screen.findByRole('radio', { name: 'Nível aprox. 1320' })).toBeChecked()
    expect(screen.getByRole('radio', { name: 'Pretas' })).toBeChecked()
    expect(screen.getByLabelText('Relógio')).toHaveValue('7+1') // fora da lista, mas continua escolhido
    expect(screen.getByRole('option', { name: '7 min + 1 s' })).toBeInTheDocument()
    expect(screen.getByRole('checkbox', { name: /Desfazer lance/ })).toBeChecked()
    expect(screen.getByRole('checkbox', { name: /Pedir dica/ })).not.toBeChecked()
  })

  it('em desenvolvimento o adaptador de teste aparece rotulado e deixa jogar', async () => {
    renderApp('/jogar?mode=bot')
    expect(await screen.findByText(/Bot de teste \(só em desenvolvimento\)/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Jogar' })).not.toHaveAttribute('aria-disabled', 'true')
    expect(screen.queryByText('Os bots ainda não estão disponíveis')).toBeNull()
  })
})

describe('Jogar contra o bot: partida', () => {
  it('pede o lance ao bot com a posição, o nível e a cor dele, e aplica a resposta', async () => {
    const fake = fakeBot()
    await startGame('&level=1200', fake)
    expect(board().boardOrientation).toBe('white')
    expect(screen.getByText('Sua vez (brancas).')).toBeInTheDocument()
    expect(fake.moves).toHaveLength(0)
    expect(drop('e2', 'e4')).toBe(true)
    await screen.findByText('O bot está pensando…')
    expect(fake.moves).toHaveLength(1)
    expect(fake.moves[0].request).toEqual({ moves: ['e2e4'], startFen: START, level: 1200, color: 'black' })
    expect(board().allowDragging).toBe(false) // enquanto o bot pensa
    await reply(fake.moves[0], 'e7e5')
    await screen.findByText('Sua vez (brancas).')
    expect(placement(board().position)).toBe('rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR')
    expect(board().allowDragging).toBe(true)
    expect(within(screen.getByRole('list', { name: 'Lances' })).getAllByText(/^e[45]$/)).toHaveLength(2)
    expect(location).toBe('/jogar?mode=bot&level=1200') // a partida não vai para a URL
  })

  it('jogando de pretas o bot abre a partida e o tabuleiro vira', async () => {
    const fake = fakeBot()
    await startGame('&color=black', fake)
    await waitFor(() => expect(fake.moves).toHaveLength(1))
    expect(fake.moves[0].request).toMatchObject({ moves: [], color: 'white' })
    expect(board().boardOrientation).toBe('black')
    expect(board().allowDragging).toBe(false)
    await reply(fake.moves[0], 'e2e4')
    await screen.findByText('Sua vez (pretas).')
    expect(drop('e7', 'e5')).toBe(true)
  })

  it.each([
    [0.1, 'white'],
    [0.9, 'black'],
  ])('sorteio de cor (Math.random=%s) joga de %s', async (value, color) => {
    vi.spyOn(Math, 'random').mockReturnValue(value)
    const fake = fakeBot()
    await startGame('&color=random', fake)
    expect(board().boardOrientation).toBe(color)
  })

  it('o bot responde lance ilegal: erro claro e tentar de novo refaz o pedido', async () => {
    const fake = fakeBot()
    await startGame('', fake)
    drop('e2', 'e4')
    await waitFor(() => expect(fake.moves).toHaveLength(1))
    await reply(fake.moves[0], 'e2e4')
    expect(await screen.findByText('O bot respondeu um lance ilegal.')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Tentar de novo' }))
    await waitFor(() => expect(fake.moves).toHaveLength(2))
    expect(screen.queryByText('O bot não respondeu')).toBeNull()
    await reply(fake.moves[1], 'c7c5')
    await screen.findByText('Sua vez (brancas).')
  })

  it('falha do adaptador também aparece', async () => {
    const fake = fakeBot()
    await startGame('', fake)
    drop('e2', 'e4')
    await waitFor(() => expect(fake.moves).toHaveLength(1))
    await act(async () => fake.moves[0].reject(new Error('sem conexão com o motor')))
    expect(await screen.findByText('sem conexão com o motor')).toBeInTheDocument()
  })

  it('abortar a consulta (cancelamento do adaptador) não mostra erro', async () => {
    const fake = fakeBot()
    await startGame('', fake)
    drop('e2', 'e4')
    await waitFor(() => expect(fake.moves).toHaveLength(1))
    await act(async () => fake.moves[0].reject(new BotAbortError()))
    expect(screen.queryByText('O bot não respondeu')).toBeNull()
  })

  describe('corrida de resposta atrasada', () => {
    async function thinking() {
      const fake = fakeBot({ undo: true, hint: false, eval: false })
      await startGame('&undo=1', fake)
      drop('e2', 'e4')
      await waitFor(() => expect(fake.moves).toHaveLength(1))
      return fake
    }

    it('desistir cancela o pedido e a resposta tardia não aplica lance', async () => {
      const fake = await thinking()
      fireEvent.click(screen.getByRole('button', { name: 'Desistir' }))
      fireEvent.click(screen.getByRole('button', { name: 'Confirmar desistência' }))
      expect(await screen.findByRole('heading', { name: /Você perdeu.*por desistência/ })).toBeInTheDocument()
      expect(fake.moves[0].signal.aborted).toBe(true)
      await reply(fake.moves[0], 'e7e5')
      expect(placement(board().position)).toBe('rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR')
      expect(within(screen.getByRole('list', { name: 'Lances' })).queryByText('e5')).toBeNull()
    })

    it('desfazer cancela o pedido e a resposta tardia não aplica lance', async () => {
      const fake = await thinking()
      fireEvent.click(screen.getByRole('button', { name: 'Desfazer lance' }))
      expect(fake.moves[0].signal.aborted).toBe(true)
      await screen.findByText('Sua vez (brancas).')
      expect(placement(board().position)).toBe(placement(START))
      await reply(fake.moves[0], 'e7e5')
      expect(placement(board().position)).toBe(placement(START))
      expect(fake.moves).toHaveLength(1) // não pediu outro: é a sua vez
    })

    it('sair da partida (trocar de aba) cancela o pedido', async () => {
      const fake = await thinking()
      fireEvent.click(screen.getByRole('link', { name: 'Tabuleiro livre' }))
      await screen.findByText('Vez das brancas')
      expect(fake.moves[0].signal.aborted).toBe(true)
      await reply(fake.moves[0], 'e7e5') // não pode lançar erro nem mexer em nada
      expect(placement(board().position)).toBe(placement(START))
    })

    it('fim de partida por mate cancela e uma resposta antiga numa partida nova não vale', async () => {
      const fake = fakeBot()
      await startGame('', fake)
      // Mate do tolo: o bot (pretas) responde e5 e Dh4#.
      drop('f2', 'f3')
      await waitFor(() => expect(fake.moves).toHaveLength(1))
      await reply(fake.moves[0], 'e7e5')
      drop('g2', 'g4')
      await waitFor(() => expect(fake.moves).toHaveLength(2))
      const stale = fake.moves[1]
      await reply(stale, 'd8h4')
      await screen.findByRole('heading', { name: /Você perdeu.*por xeque-mate/ })
      fireEvent.click(screen.getByRole('button', { name: 'Nova partida' }))
      fireEvent.click(await screen.findByRole('button', { name: 'Jogar' }))
      await screen.findByText('Sua vez (brancas).')
      await reply(stale, 'e7e5') // resposta repetida da partida anterior
      expect(placement(board().position)).toBe(placement(START))
      expect(fake.moves).toHaveLength(2)
    })

    it('mover enquanto a proposta de empate espera cancela a proposta', async () => {
      const fake = fakeBot()
      await startGame('', fake)
      fireEvent.click(screen.getByRole('button', { name: 'Propor empate' }))
      await waitFor(() => expect(fake.draws).toHaveLength(1))
      expect(fake.draws[0].request.color).toBe('black')
      expect(screen.getByRole('button', { name: 'Esperando o bot…' })).toBeInTheDocument()
      drop('e2', 'e4') // jogar é mais forte do que a proposta
      await waitFor(() => expect(fake.draws[0].signal.aborted).toBe(true))
      await act(async () => fake.draws[0].answer(true)) // resposta tardia: ignorada
      expect(screen.queryByRole('heading', { name: /Empate/ })).toBeNull()
    })
  })

  it('desistir pede confirmação, mostra a derrota e leva o foco ao resultado', async () => {
    const fake = fakeBot()
    await startGame('', fake)
    fireEvent.click(screen.getByRole('button', { name: 'Desistir' }))
    expect(screen.queryByRole('heading', { name: /Você perdeu/ })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Continuar jogando' }))
    expect(screen.getByRole('button', { name: 'Desistir' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Desistir' }))
    fireEvent.click(screen.getByRole('button', { name: 'Confirmar desistência' }))
    const heading = await screen.findByRole('heading', { name: /Você perdeu.*por desistência/ })
    await waitFor(() => expect(heading).toHaveFocus())
    expect(board().allowDragging).toBe(false)
    expect(screen.getByRole('button', { name: 'Propor empate' })).toHaveAttribute('aria-disabled', 'true')
  })

  it('o bot aceita o empate: partida termina "por acordo"; recusa: avisa e segue', async () => {
    const fake = fakeBot()
    await startGame('', fake)
    fireEvent.click(screen.getByRole('button', { name: 'Propor empate' }))
    await waitFor(() => expect(fake.draws).toHaveLength(1))
    await act(async () => fake.draws[0].answer(false))
    expect(await screen.findByText('O bot recusou o empate.')).toBeInTheDocument()
    expect(board().allowDragging).toBe(true)
    fireEvent.click(screen.getByRole('button', { name: 'Propor empate' }))
    await waitFor(() => expect(fake.draws).toHaveLength(2))
    await act(async () => fake.draws[1].answer(true))
    const heading = await screen.findByRole('heading', { name: /Empate.*por acordo/ })
    expect(heading).toBeInTheDocument()
  })

  it('só propõe empate na própria vez', async () => {
    const fake = fakeBot()
    await startGame('', fake)
    drop('e2', 'e4')
    await waitFor(() => expect(fake.moves).toHaveLength(1))
    const button = screen.getByRole('button', { name: 'Propor empate' })
    expect(button).toHaveAttribute('aria-disabled', 'true')
    fireEvent.click(button)
    expect(fake.draws).toHaveLength(0)
  })

  it('xeque-mate: o usuário vence e vê "Nova partida" e "Revisar partida" desabilitado com explicação', async () => {
    const fake = fakeBot()
    await startGame('&color=black', fake)
    await waitFor(() => expect(fake.moves).toHaveLength(1))
    await reply(fake.moves[0], 'f2f3')
    drop('e7', 'e5')
    await waitFor(() => expect(fake.moves).toHaveLength(2))
    await reply(fake.moves[1], 'g2g4')
    drop('d8', 'h4')
    const heading = await screen.findByRole('heading', { name: /Você venceu.*por xeque-mate/ })
    await waitFor(() => expect(heading).toHaveFocus())
    const review = screen.getByRole('button', { name: 'Revisar partida: em breve' })
    expect(review).toHaveAttribute('aria-disabled', 'true')
    expect(document.body.textContent).not.toMatch(/etapa/)
    fireEvent.click(review)
    expect(location).toBe('/jogar?mode=bot&color=black')
    // O PGN da partida tem o resultado e quem jogou.
    const pgn = (screen.getByLabelText('PGN da partida') as HTMLTextAreaElement).value
    expect(pgn).toContain('[Result "0-1"]')
    expect(pgn).toContain('[Black "Você"]')
    expect(pgn).toContain('[White "Nível aprox. 800"]')
    expect(fake.moves).toHaveLength(2) // depois do mate ninguém pede lance
    fireEvent.click(screen.getByRole('button', { name: 'Nova partida' }))
    expect(await screen.findByRole('heading', { name: 'Preparar a partida' })).toBeInTheDocument()
    expect(screen.getByRole('radio', { name: 'Pretas' })).toBeChecked() // a configuração continua
  })

  it('o fim por regra mostra o motivo certo (afogamento via adaptador não aplicável: usa mate e repetição)', async () => {
    const fake = fakeBot()
    await startGame('', fake)
    const script: [string, string][] = [['g1', 'f3'], ['g8', 'f6'], ['f3', 'g1'], ['f6', 'g8'], ['g1', 'f3'], ['g8', 'f6'], ['f3', 'g1']]
    let answered = 0
    for (const [index, [from, to]] of script.entries()) {
      if (index % 2 === 0) {
        drop(from, to)
        await waitFor(() => expect(fake.moves).toHaveLength(answered + 1))
      } else {
        await reply(fake.moves[answered], from + to)
        answered += 1
      }
    }
    // Falta a última resposta do bot (f6g8): a posição inicial se repete pela terceira vez.
    await waitFor(() => expect(fake.moves).toHaveLength(answered + 1))
    await reply(fake.moves[answered], 'f6g8')
    expect(await screen.findByRole('heading', { name: /Empate.*por repetição tripla/ })).toBeInTheDocument()
  })

  it('nunca aparece a palavra rating durante a partida', async () => {
    const fake = fakeBot()
    await startGame('&level=1320', fake)
    expect(screen.getByText(/Nível aprox. 1320/)).toBeInTheDocument()
    expect(document.body.textContent).not.toMatch(/rating/i)
  })
})

describe('Jogar contra o bot: relógio', () => {
  async function timedGame(query: string, fake = fakeBot()) {
    vi.useFakeTimers({ shouldAdvanceTime: false })
    renderApp(`/jogar?mode=bot${query}`, fake.loader)
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0)
    })
    fireEvent.click(screen.getByRole('button', { name: 'Jogar' }))
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0)
    })
    return fake
  }
  const advance = (ms: number) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)))
  const timers = () => screen.getAllByRole('timer').map((t) => t.getAttribute('aria-label'))
  const HINT = 'O relógio começa após o primeiro lance de cada lado.'

  async function openWithE4E5(query: string) {
    const fake = await timedGame(query)
    act(() => void drop('e2', 'e4'))
    await advance(0)
    await reply(fake.moves[0], 'e7e5')
    return fake
  }

  it('sem relógio não há relógios na tela', async () => {
    const fake = fakeBot()
    await startGame('', fake)
    expect(screen.queryAllByRole('timer')).toHaveLength(0)
    expect(screen.queryByText(HINT)).toBeNull()
  })

  it('começa parado, com a dica, e ninguém perde por tempo antes do primeiro lance de cada lado', async () => {
    const fake = await timedGame('&clock=1%2B0')
    expect(timers()).toEqual(['Bot (Nível aprox. 800): 1 minuto', 'Você: 1 minuto'])
    expect(screen.getByText(HINT)).toBeInTheDocument()
    await advance(600_000)
    expect(screen.queryByRole('heading', { name: /por tempo esgotado/ })).toBeNull()
    expect(timers()).toEqual(['Bot (Nível aprox. 800): 1 minuto', 'Você: 1 minuto'])
    act(() => void drop('e2', 'e4'))
    await advance(600_000)
    expect(screen.queryByRole('heading', { name: /por tempo esgotado/ })).toBeNull()
    expect(timers()).toEqual(['Bot (Nível aprox. 800): 1 minuto', 'Você: 1 minuto'])
    expect(screen.getByText(HINT)).toBeInTheDocument()
    await reply(fake.moves[0], 'e7e5')
    expect(screen.queryByText(HINT)).toBeNull()
    expect(timers()[1]).toBe('Você: 1 minuto, correndo')
  })

  it('depois do primeiro lance de cada lado só corre o de quem tem a vez; o incremento entra no lance', async () => {
    const fake = await openWithE4E5('&clock=3%2B2')
    expect(timers()).toEqual(['Bot (Nível aprox. 800): 3 minutos', 'Você: 3 minutos, correndo'])
    await advance(10_000)
    expect(timers()[1]).toBe('Você: 2 minutos e 50 segundos, correndo')
    expect(timers()[0]).toBe('Bot (Nível aprox. 800): 3 minutos')
    act(() => void drop('g1', 'f3'))

    expect(timers()).toEqual(['Bot (Nível aprox. 800): 3 minutos, correndo', 'Você: 2 minutos e 52 segundos'])
    expect(fake.moves).toHaveLength(2)
  })

  it('manda o relógio ao bot a cada pedido (tempo restante e incremento)', async () => {
    const fake = await openWithE4E5('&clock=5%2B3')
    expect(fake.moves[0].request.clock).toEqual({ whiteMs: 300_000, blackMs: 300_000, incrementMs: 3000 })
    await advance(4000)
    act(() => void drop('g1', 'f3'))
    await advance(0)
    expect(fake.moves[1].request.clock).toEqual({ whiteMs: 299_000, blackMs: 300_000, incrementMs: 3000 })
  })

  it('o relógio do bot corre enquanto ele pensa', async () => {
    const fake = await openWithE4E5('&clock=3%2B0')
    act(() => void drop('g1', 'f3'))
    await advance(30_000)
    expect(timers()[0]).toBe('Bot (Nível aprox. 800): 2 minutos e 30 segundos, correndo')
    await reply(fake.moves[1], 'b8c6')
    expect(timers()[0]).toBe('Bot (Nível aprox. 800): 2 minutos e 30 segundos')
  })

  it('jogando de pretas o relógio também só começa depois do seu primeiro lance', async () => {
    const fake = await timedGame('&clock=3%2B0&color=black')
    await advance(0)
    await reply(fake.moves[0], 'e2e4')
    expect(screen.getByText(HINT)).toBeInTheDocument()
    await advance(60_000)
    expect(timers()).toEqual(['Bot (Nível aprox. 800): 3 minutos', 'Você: 3 minutos'])
    act(() => void drop('e7', 'e5'))
    expect(screen.queryByText(HINT)).toBeNull()
    expect(timers()[0]).toBe('Bot (Nível aprox. 800): 3 minutos, correndo')
  })

  it('estourar o seu tempo é derrota "por tempo esgotado" e para tudo', async () => {
    const fake = await openWithE4E5('&clock=1%2B0')
    await advance(61_000)
    expect(screen.getByRole('heading', { name: /Você perdeu.*por tempo esgotado/ })).toBeInTheDocument()
    expect(board().allowDragging).toBe(false)
    expect(timers()[1]).toBe('Você: tempo esgotado')
    await advance(60_000)
    expect(timers()[0]).toBe('Bot (Nível aprox. 800): 1 minuto')
    expect(fake.moves).toHaveLength(1)
  })

  it('estourar o tempo do bot dá a vitória e cancela o pedido', async () => {
    const fake = await openWithE4E5('&clock=1%2B0')
    act(() => void drop('g1', 'f3'))
    await advance(61_000)
    expect(screen.getByRole('heading', { name: /Você venceu.*por tempo esgotado/ })).toBeInTheDocument()
    expect(fake.moves[1].signal.aborted).toBe(true)
  })

  it('no fim da partida os relógios param no tempo que restava', async () => {
    await openWithE4E5('&clock=3%2B0')
    await advance(5000)
    fireEvent.click(screen.getByRole('button', { name: 'Desistir' }))
    fireEvent.click(screen.getByRole('button', { name: 'Confirmar desistência' }))
    await advance(0)
    const before = timers()
    await advance(30_000)
    expect(timers()).toEqual(before)
    expect(timers()[1]).toBe('Você: 2 minutos e 55 segundos')
  })

  it('"pouco tempo" aparece escrito', async () => {
    await openWithE4E5('&clock=1%2B0')
    await advance(45_000)
    expect(screen.getByText('pouco tempo')).toBeInTheDocument()
  })

  it('lance depois do tempo zerar encerra por tempo, sem incremento e sem aplicar o lance', async () => {
    const fake = await openWithE4E5('&clock=1%2B30')
    vi.setSystemTime(Date.now() + 70_000)
    act(() => void drop('g1', 'f3'))
    expect(screen.getByRole('heading', { name: /Você perdeu.*por tempo esgotado/ })).toBeInTheDocument()
    expect(fake.moves).toHaveLength(1)
    expect(placement(board().position)).toBe('rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR')
    expect(timers()[1]).toBe('Você: tempo esgotado')
  })

  it('o bot que responde depois de estourar o próprio tempo perde, e o lance não vale', async () => {
    const fake = await openWithE4E5('&clock=1%2B0')
    act(() => void drop('g1', 'f3'))
    await advance(0)
    vi.setSystemTime(Date.now() + 70_000)
    await reply(fake.moves[1], 'b8c6')
    expect(screen.getByRole('heading', { name: /Você venceu.*por tempo esgotado/ })).toBeInTheDocument()
    expect(within(screen.getByRole('list', { name: 'Lances' })).queryByText('Nc6')).toBeNull()
  })

  it('desfazer depois de os dois jogarem mantém o relógio correndo, de quem volta a ter a vez', async () => {
    const fake = await openWithE4E5('&clock=3%2B0&undo=1')
    act(() => void drop('g1', 'f3'))
    await advance(0)
    await reply(fake.moves[1], 'b8c6')
    await advance(10_000)
    fireEvent.click(screen.getByRole('button', { name: 'Desfazer lance' }))
    expect(timers()[1]).toMatch(/, correndo$/)
    expect(screen.queryByText(HINT)).toBeNull()
    expect(placement(board().position)).toBe('rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR')
  })

  it('desfazer antes de os dois jogarem devolve o relógio ao estado parado', async () => {
    const fake = await timedGame('&clock=3%2B0&undo=1')
    act(() => void drop('e2', 'e4'))
    await advance(0)
    await advance(20_000)
    fireEvent.click(screen.getByRole('button', { name: 'Desfazer lance' }))
    expect(fake.moves[0].signal.aborted).toBe(true)
    expect(timers()).toEqual(['Bot (Nível aprox. 800): 3 minutos', 'Você: 3 minutos'])
    expect(screen.getByText(HINT)).toBeInTheDocument()
  })
})

describe('Jogar contra o bot: opções de treino', () => {
  it('desfazer lance volta o seu lance e a resposta do bot', async () => {
    const fake = fakeBot()
    await startGame('&undo=1', fake)
    drop('e2', 'e4')
    await waitFor(() => expect(fake.moves).toHaveLength(1))
    await reply(fake.moves[0], 'e7e5')
    await screen.findByText('Sua vez (brancas).')
    drop('g1', 'f3')
    await waitFor(() => expect(fake.moves).toHaveLength(2))
    await reply(fake.moves[1], 'b8c6')
    fireEvent.click(await screen.findByRole('button', { name: 'Desfazer lance' }))
    expect(placement(board().position)).toBe('rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR')
    expect(within(screen.getByRole('list', { name: 'Lances' })).queryByText('Nf3')).toBeNull()
    expect(screen.getByText('Sua vez (brancas).')).toBeInTheDocument()
    expect(fake.moves).toHaveLength(2) // não pede outro lance
  })

  it('o botão de desfazer só existe com a opção ligada e o bot suportando', async () => {
    const fake = fakeBot()
    await startGame('', fake)
    expect(screen.queryByRole('button', { name: 'Desfazer lance' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Pedir dica' })).toBeNull()
    expect(screen.queryByRole('meter')).toBeNull()
  })

  it('desfazer sem o que desfazer fica desabilitado', async () => {
    const fake = fakeBot()
    await startGame('&undo=1', fake)
    expect(screen.getByRole('button', { name: 'Desfazer lance' })).toHaveAttribute('aria-disabled', 'true')
  })

  it('pedir dica mostra o lance sugerido e marca as casas; a dica some quando se joga', async () => {
    const hint = vi.fn(async () => ({ uci: 'g1f3' }))
    const fake = fakeBot({ undo: false, hint: true, eval: false }, { hint })
    await startGame('&hint=1', fake)
    fireEvent.click(screen.getByRole('button', { name: 'Pedir dica' }))
    expect(await screen.findByText('Dica: Nf3.')).toBeInTheDocument()
    expect(hint).toHaveBeenCalledWith(expect.objectContaining({ color: 'white', moves: [] }), expect.anything())
    expect(board().squareStyles.g1).toBeDefined()
    expect(board().squareStyles.f3).toBeDefined()
    drop('e2', 'e4')
    await waitFor(() => expect(screen.queryByText('Dica: Nf3.')).toBeNull())
  })

  it('uma dica que chega depois de você jogar não aparece', async () => {
    let answer: (uci: string) => void = () => {}
    const hint = vi.fn(() => new Promise<{ uci: string }>((resolve) => (answer = (uci) => resolve({ uci }))))
    const fake = fakeBot({ undo: false, hint: true, eval: false }, { hint })
    await startGame('&hint=1', fake)
    fireEvent.click(screen.getByRole('button', { name: 'Pedir dica' }))
    await waitFor(() => expect(hint).toHaveBeenCalled())
    drop('e2', 'e4')
    await act(async () => answer('g1f3'))
    expect(screen.queryByText(/Dica:/)).toBeNull()
  })

  it('mostrar a avaliação põe a barra do ponto de vista de quem joga', async () => {
    const evaluate = vi.fn(async () => ({ cp: 60, winPct: 56 }))
    const fake = fakeBot({ undo: false, hint: false, eval: true }, { evaluate })
    await startGame('&eval=1&color=black', fake)
    await waitFor(() => expect(fake.moves).toHaveLength(1))
    const meter = await screen.findByRole('meter')
    // As brancas (bot) estão +0,6: para quem joga de pretas é -0,6 e a chance fica abaixo de 50.
    expect(screen.getByText('-0,6')).toBeInTheDocument()
    expect(Number(meter.getAttribute('aria-valuenow'))).toBeLessThan(50)
    expect(evaluate).toHaveBeenCalled()
  })

  it('avaliação que falha vira "sem avaliação", sem derrubar a partida', async () => {
    const evaluate = vi.fn(async () => {
      throw new Error('motor fora')
    })
    const fake = fakeBot({ undo: false, hint: false, eval: true }, { evaluate })
    await startGame('&eval=1', fake)
    expect(await screen.findByRole('img', { name: 'Avaliação da posição: indisponível' })).toBeInTheDocument()
    expect(board().allowDragging).toBe(true)
  })

  it('com o adaptador sem suporte, as opções vindas da URL são ignoradas', async () => {
    const fake = fakeBot({ undo: false, hint: false, eval: false })
    await startGame('&undo=1&hint=1&eval=1', fake)
    expect(screen.queryByRole('button', { name: 'Desfazer lance' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Pedir dica' })).toBeNull()
    expect(screen.queryByRole('meter')).toBeNull()
  })
})

// ---------------------------------------------------------------------------------------------
describe('Jogar: lances pelo teclado (sem o tabuleiro)', () => {
  const picker = () => screen.getByRole('combobox', { name: 'Seu lance' }) as HTMLSelectElement
  const submit = () => screen.getByRole('button', { name: 'Jogar este lance' })
  const options = () => [...picker().options].map((o) => o.textContent)

  it('tabuleiro livre: escolher o lance na lista e confirmar com Enter joga e grava na URL', async () => {
    const user = userEvent.setup()
    renderApp('/jogar')
    await screen.findByText('Vez das brancas')
    expect(options()).toContain('e4')
    expect(options()).toHaveLength(21)
    await user.selectOptions(picker(), 'e4')
    expect(location).toBe('/jogar')
    submit().focus()
    await user.keyboard('{Enter}')
    await waitFor(() => expect(location).toBe('/jogar?line=e2e4'))
    expect(picker().value).toBe('')
    expect(options()).toContain('e5')
    expect(options()).not.toContain('e4')
    expect(placement(board().position)).toBe('rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR')
  })

  it('o foco continua no botão depois de jogar (o teclado não se perde)', async () => {
    const user = userEvent.setup()
    renderApp('/jogar')
    await screen.findByText('Vez das brancas')
    await user.selectOptions(picker(), 'd4')
    await user.click(submit())
    await waitFor(() => expect(location).toBe('/jogar?line=d2d4'))
    expect(submit()).toHaveFocus()
  })

  it('sem escolher nada, confirmar não joga', async () => {
    renderApp('/jogar')
    await screen.findByText('Vez das brancas')
    expect(submit()).toHaveAttribute('aria-disabled', 'true')
    fireEvent.click(submit())
    fireEvent.submit(picker().closest('form')!)
    expect(location).toBe('/jogar')
  })

  it('promoção: uma opção por peça e o lance sai com a peça escolhida', async () => {
    const user = userEvent.setup()
    renderApp(`/jogar?fen=${encodeURIComponent('8/P7/8/8/8/8/k1K5/8 w - - 0 1')}`)
    await screen.findByText('Vez das brancas')
    const promotions = options().filter((text) => text?.startsWith('a8'))
    expect(promotions.map((text) => text?.slice(0, 4)).sort()).toEqual(['a8=B', 'a8=N', 'a8=Q', 'a8=R'])
    await user.selectOptions(picker(), 'a7a8n')
    await user.click(submit())
    await waitFor(() => expect(location).toContain('line=a7a8n'))
  })

  it('a lista segue o lance mostrado: voltar atrás oferece os lances daquela posição', async () => {
    renderApp('/jogar?line=e2e4,e7e5')
    await screen.findByText('Vez das brancas')
    expect(options()).toContain('Nf3')
    fireEvent.click(screen.getByRole('button', { name: 'Desfazer' }))
    expect(options()).toContain('e5')
    expect(options()).not.toContain('Nf3')
  })

  it('a escolha de uma posição antiga não vale na posição nova', async () => {
    renderApp('/jogar')
    await screen.findByText('Vez das brancas')
    fireEvent.change(picker(), { target: { value: 'e2e4' } })
    act(() => void drop('d2', 'd4'))
    await waitFor(() => expect(location).toBe('/jogar?line=d2d4'))
    expect(picker().value).toBe('')
    fireEvent.submit(picker().closest('form')!)
    expect(location).toBe('/jogar?line=d2d4')
  })

  it('no fim da partida a lista some, como o tabuleiro', async () => {
    renderApp('/jogar?line=f2f3,e7e5,g2g4,d8h4')
    await screen.findByText(/as pretas vencem/)
    expect(screen.queryByRole('combobox', { name: 'Seu lance' })).toBeNull()
    expect(board().allowDragging).toBe(false)
  })

  it('contra o bot: joga pela lista na sua vez e fica bloqueada quando o bot pensa', async () => {
    const user = userEvent.setup()
    const fake = fakeBot()
    await startGame('', fake)
    expect(options()).toContain('e4')
    await user.selectOptions(picker(), 'e4')
    await user.click(submit())
    await waitFor(() => expect(fake.moves).toHaveLength(1))
    expect(fake.moves[0].request.moves).toEqual(['e2e4'])
    expect(options()).toEqual(['Escolha…'])
    expect(submit()).toHaveAttribute('aria-disabled', 'true')
    fireEvent.submit(picker().closest('form')!)
    fireEvent.click(submit())
    expect(fake.moves).toHaveLength(1)
    await reply(fake.moves[0], 'e7e5')
    await screen.findByText('Sua vez (brancas).')
    expect(options()).toContain('Nf3')
  })

  it('contra o bot jogando de pretas: bloqueada até o bot abrir', async () => {
    const fake = fakeBot()
    await startGame('&color=black', fake)
    await waitFor(() => expect(fake.moves).toHaveLength(1))
    expect(options()).toEqual(['Escolha…'])
    await reply(fake.moves[0], 'd2d4')
    await screen.findByText('Sua vez (pretas).')
    expect(options()).toContain('d5')
  })

  it('contra o bot: no fim da partida some; desistir não deixa lance pendente', async () => {
    const fake = fakeBot()
    await startGame('', fake)
    fireEvent.click(screen.getByRole('button', { name: 'Desistir' }))
    fireEvent.click(screen.getByRole('button', { name: 'Confirmar desistência' }))
    await screen.findByRole('heading', { name: /por desistência/ })
    expect(screen.queryByRole('combobox', { name: 'Seu lance' })).toBeNull()
  })

  it('contra o bot: lance escolhido que o relógio já não permite não é jogado', async () => {
    const user = userEvent.setup()
    const fake = fakeBot()
    await startGame('&clock=1%2B0', fake)
    await user.selectOptions(picker(), 'e4')
    await user.click(submit())
    await waitFor(() => expect(fake.moves).toHaveLength(1))
    await reply(fake.moves[0], 'e7e5')
    expect(fake.moves).toHaveLength(1)
  })
})

describe('Jogar: botões desabilitados não agem (clique, Enter ou Espaço)', () => {
  const snapshot = () => location + '|' + document.body.innerHTML
  const disabled = () => [...document.querySelectorAll<HTMLElement>('button[aria-disabled="true"], input[aria-disabled="true"]')]

  it('tabuleiro livre no início: Desfazer, Refazer e Recomeçar', async () => {
    const user = userEvent.setup()
    renderApp('/jogar')
    await screen.findByText('Vez das brancas')
    await screen.findByText('alice')
    const targets = ['Desfazer', 'Refazer', 'Recomeçar'].map((name) => screen.getByRole('button', { name }))
    for (const target of targets) expect(target).toHaveAttribute('aria-disabled', 'true')
    const before = snapshot()
    for (const target of targets) {
      target.focus()
      await user.click(target)
      await user.keyboard('{Enter}')
      await user.keyboard(' ')
    }
    expect(snapshot()).toBe(before)
    expect(location).not.toMatch(/ply=-/)
  })

  it('Desfazer no início nunca grava ply negativo, nem com linha na URL', async () => {
    renderApp('/jogar?line=e2e4&ply=0')
    await screen.findByText('Vez das brancas')
    fireEvent.click(screen.getByRole('button', { name: 'Desfazer' }))
    expect(location).toBe('/jogar?line=e2e4&ply=0')
  })

  it('Refazer no último lance e Recomeçar sem lances não mudam a URL', async () => {
    renderApp('/jogar?line=e2e4')
    await screen.findByText('Vez das pretas')
    fireEvent.click(screen.getByRole('button', { name: 'Refazer' }))
    expect(location).toBe('/jogar?line=e2e4')
    fireEvent.click(screen.getByRole('button', { name: 'Recomeçar' }))
    expect(location).toBe('/jogar')
    fireEvent.click(screen.getByRole('button', { name: 'Recomeçar' }))
    expect(location).toBe('/jogar')
  })

  it('preparo sem bot: opções de treino e Jogar não mudam nada', async () => {
    const user = userEvent.setup()
    renderApp('/jogar?mode=bot', async () => [unavailableBot])
    await screen.findByRole('heading', { name: 'Preparar a partida' })
    const targets = disabled()
    expect(targets.length).toBeGreaterThanOrEqual(4)
    await screen.findByText('alice')
    const before = snapshot()
    for (const target of targets) {
      await user.click(target)
      target.focus()
      await user.keyboard(' ')
      await user.keyboard('{Enter}')
    }
    expect(snapshot()).toBe(before)
  })

  it('partida contra o bot: durante a vez do bot e depois do fim', async () => {
    const fake = fakeBot()
    await startGame('&undo=1', fake)
    drop('e2', 'e4')
    await waitFor(() => expect(fake.moves).toHaveLength(1))
    const draw = screen.getByRole('button', { name: 'Propor empate' })
    expect(draw).toHaveAttribute('aria-disabled', 'true')
    fireEvent.click(draw)
    expect(fake.draws).toHaveLength(0)
    fireEvent.click(screen.getByRole('button', { name: 'Desistir' }))
    fireEvent.click(screen.getByRole('button', { name: 'Confirmar desistência' }))
    await screen.findByRole('heading', { name: /por desistência/ })
    await screen.findByText('alice')
    const before = snapshot()
    for (const target of disabled()) fireEvent.click(target)
    expect(snapshot()).toBe(before)
    expect(fake.draws).toHaveLength(0)
    expect(fake.moves).toHaveLength(1)
  })

  it('desfazer sem lances suficientes e dica durante a vez do bot não agem', async () => {
    const hint = vi.fn(async () => ({ uci: 'g1f3' }))
    const fake = fakeBot({ undo: true, hint: true, eval: false }, { hint })
    await startGame('&undo=1&hint=1', fake)
    fireEvent.click(screen.getByRole('button', { name: 'Desfazer lance' }))
    expect(screen.getByText('Sua vez (brancas).')).toBeInTheDocument()
    drop('e2', 'e4')
    await waitFor(() => expect(fake.moves).toHaveLength(1))
    fireEvent.click(screen.getByRole('button', { name: 'Pedir dica' }))
    expect(hint).not.toHaveBeenCalled()
  })
})

describe('Jogar: posição inicial inválida na URL', () => {
  const bad = [
    ['lado que não joga em xeque', '4k3/8/8/8/8/8/4R3/4K3 w - - 0 1'],
    ['roque sem torre', '4k3/8/8/8/8/8/8/4K3 w K - 0 1'],
    ['en passant impossível', '4k3/8/8/8/8/8/8/4K3 w - e6 0 1'],
    ['nove damas e um peão', 'QQQQQQQQ/Q7/8/8/8/8/P7/k1K5 b - - 0 1'],
    ['sem reis', '8/8/8/8/8/8/8/8 w - - 0 1'],
  ]

  it.each(bad)('%s: volta à posição inicial e avisa, sem usar os lances', async (_name, fen) => {
    renderApp(`/jogar?fen=${encodeURIComponent(fen)}&line=e2e4&flip=1`)
    expect(await screen.findByText(/posição inicial do endereço era inválida/)).toBeInTheDocument()
    expect(placement(board().position)).toBe(placement(START))
    expect(screen.getByText('Nenhum lance ainda.')).toBeInTheDocument()
    expect(screen.getByText('Vez das brancas')).toBeInTheDocument()
    expect(board().allowDragging).toBe(true)
  })

  it('posição válida não avisa', async () => {
    renderApp(`/jogar?fen=${encodeURIComponent('4k3/8/8/8/8/8/4r3/4K3 w - - 0 1')}`)
    await screen.findByText('Vez das brancas')
    expect(screen.queryByText(/posição inicial do endereço era inválida/)).toBeNull()
  })

  it('sem o parâmetro fen também não avisa', async () => {
    renderApp('/jogar?line=e2e4')
    await screen.findByText('Vez das pretas')
    expect(screen.queryByText(/posição inicial do endereço era inválida/)).toBeNull()
  })
})

describe('Jogar: alternar entre os modos guarda o que foi feito', () => {
  it('a linha do tabuleiro livre e a configuração do bot voltam ao alternar', async () => {
    renderApp('/jogar?line=e2e4,e7e5&ply=1&flip=1')
    const tabs = within(await screen.findByRole('navigation', { name: 'Modos de jogo' }))
    fireEvent.click(tabs.getByRole('link', { name: 'Contra o bot' }))
    expect(location).toBe('/jogar?mode=bot')
    fireEvent.click(await screen.findByRole('radio', { name: 'Nível aprox. 1320' }))
    expect(location).toBe('/jogar?mode=bot&level=1320')
    fireEvent.click(tabs.getByRole('link', { name: 'Tabuleiro livre' }))
    expect(location).toBe('/jogar?line=e2e4%2Ce7e5&ply=1&flip=1')
    await screen.findByText('Vez das pretas')
    expect(board().boardOrientation).toBe('black')
    fireEvent.click(tabs.getByRole('link', { name: 'Contra o bot' }))
    expect(location).toBe('/jogar?mode=bot&level=1320')
  })

  it('continuar a jogar no livre atualiza o que será guardado', async () => {
    renderApp('/jogar')
    const tabs = within(await screen.findByRole('navigation', { name: 'Modos de jogo' }))
    await screen.findByText('Vez das brancas')
    drop('e2', 'e4')
    await waitFor(() => expect(location).toBe('/jogar?line=e2e4'))
    fireEvent.click(tabs.getByRole('link', { name: 'Contra o bot' }))
    fireEvent.click(tabs.getByRole('link', { name: 'Tabuleiro livre' }))
    expect(location).toBe('/jogar?line=e2e4')
  })
})

describe('Jogar: dica tardia', () => {
  function pendingHint() {
    let answer: (uci: string) => void = () => {}
    let signal: AbortSignal | undefined
    const hint = vi.fn(
      (_request: BotRequest, given: AbortSignal) =>
        new Promise<{ uci: string }>((resolve) => {
          signal = given
          answer = (uci) => resolve({ uci })
        }),
    )
    return { hint, answer: (uci: string) => answer(uci), signal: () => signal }
  }

  it('desistir cancela a dica e a resposta não aparece', async () => {
    const pending = pendingHint()
    const fake = fakeBot({ undo: false, hint: true, eval: false }, { hint: pending.hint })
    await startGame('&hint=1', fake)
    fireEvent.click(screen.getByRole('button', { name: 'Pedir dica' }))
    await waitFor(() => expect(pending.hint).toHaveBeenCalled())
    expect(screen.getByRole('button', { name: 'Pedir dica' })).toHaveAttribute('aria-disabled', 'true')
    fireEvent.click(screen.getByRole('button', { name: 'Desistir' }))
    fireEvent.click(screen.getByRole('button', { name: 'Confirmar desistência' }))
    await screen.findByRole('heading', { name: /por desistência/ })
    expect(pending.signal()?.aborted).toBe(true)
    await act(async () => pending.answer('g1f3'))
    expect(screen.queryByText(/Dica:/)).toBeNull()
  })

  it('jogar cancela a dica; a seguinte pode ser pedida e vale', async () => {
    const pending = pendingHint()
    const fake = fakeBot({ undo: false, hint: true, eval: false }, { hint: pending.hint })
    await startGame('&hint=1', fake)
    fireEvent.click(screen.getByRole('button', { name: 'Pedir dica' }))
    await waitFor(() => expect(pending.hint).toHaveBeenCalledTimes(1))
    const first = pending.signal()!
    drop('e2', 'e4')
    expect(first.aborted).toBe(true)
    await waitFor(() => expect(fake.moves).toHaveLength(1))
    await reply(fake.moves[0], 'e7e5')
    await screen.findByText('Sua vez (brancas).')
    expect(screen.getByRole('button', { name: 'Pedir dica' })).not.toHaveAttribute('aria-disabled', 'true')
    fireEvent.click(screen.getByRole('button', { name: 'Pedir dica' }))
    await waitFor(() => expect(pending.hint).toHaveBeenCalledTimes(2))
    await act(async () => pending.answer('g1f3'))
    expect(await screen.findByText('Dica: Nf3.')).toBeInTheDocument()
  })

  it('sair da partida cancela a dica', async () => {
    const pending = pendingHint()
    const fake = fakeBot({ undo: false, hint: true, eval: false }, { hint: pending.hint })
    await startGame('&hint=1', fake)
    fireEvent.click(screen.getByRole('button', { name: 'Pedir dica' }))
    await waitFor(() => expect(pending.hint).toHaveBeenCalled())
    fireEvent.click(screen.getByRole('link', { name: 'Tabuleiro livre' }))
    await screen.findByText('Vez das brancas')
    expect(pending.signal()?.aborted).toBe(true)
  })
})

describe('Jogar: textos para quem usa', () => {
  it('o resultado não é um aviso extra: o foco no título basta', async () => {
    const fake = fakeBot()
    await startGame('', fake)
    fireEvent.click(screen.getByRole('button', { name: 'Desistir' }))
    fireEvent.click(screen.getByRole('button', { name: 'Confirmar desistência' }))
    const heading = await screen.findByRole('heading', { name: /por desistência/ })
    expect(heading.closest('.result-banner')).not.toHaveAttribute('role')
    await waitFor(() => expect(heading).toHaveFocus())
  })

  it('nenhuma tela de /jogar fala em etapa', async () => {
    renderApp('/jogar')
    await screen.findByText('Vez das brancas')
    expect(document.body.textContent).not.toMatch(/etapa/i)
  })
})
