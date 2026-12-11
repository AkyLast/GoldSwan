// Etapa 6: tela de Dicas (status do LLM, auditoria, geração, lista, histórico).
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter, useLocation, useNavigate } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { readFileSync } from 'node:fs'
import { App } from './App'
import type {
  Tip,
  TipBatch,
  TipsGeneration,
  TipsList,
  TipsStatus,
  TipsSummary,
} from './api/types'
import { actionHref, describeStat, readTipsParams, tipsLink } from './tips'
import { readTrainingParams, trainingLink } from './training'

const json = (data: unknown, status = 200) =>
  new Response(JSON.stringify(data), { status, headers: { 'Content-Type': 'application/json' } })
const apiError = (code: string, message: string, status = 409) => json({ error: { code, message } }, status)

const IDLE: TipsGeneration = {
  state: 'idle', step: null, started_at: null, finished_at: null, error: null, message: null, data_may_have_been_sent: null, result: null,
}
const RUNNING: TipsGeneration = { ...IDLE, state: 'running', step: 'waiting_provider', started_at: '2026-12-09T14:30:00Z' }

const LOCAL: TipsStatus = {
  configured: true, problem: null, provider: 'openai_compat', model: 'llama3', api_key_set: false, problem_message: null,
  destination: { host: 'localhost', local: true, via_proxy: false },
  limits: { max_tips: 5, key_positions: 8, timeout_seconds: 120 }, prompt_version: 1, generation: IDLE,
}
const EXTERNAL: TipsStatus = {
  ...LOCAL, provider: 'anthropic', model: 'claude-sonnet-5-5', api_key_set: true,
  destination: { host: 'api.anthropic.com', local: false, via_proxy: false },
}
const OFF: TipsStatus = {
  configured: false, problem: 'disabled', provider: 'none', model: null, api_key_set: false,
  problem_message: 'O recurso de dicas está desligado. Defina LLM_PROVIDER no .env para ligá-lo.',
  destination: null, limits: { max_tips: 5, key_positions: 8, timeout_seconds: 120 }, prompt_version: 1, generation: IDLE,
}

const SUMMARY: TipsSummary = {
  hash: 'abc123def456abc123def456abc123def456abc123def456abc123def456abcd',
  estimated_tokens: 3120, empty: false, reason: null,
  summary: {
    scope: { games: 3200, analyzed_games: 100, games_without_analysis: 3100, small_sample: false, trimmed: false },
    phases: [{ id: 'phase.middlegame' }], key_positions: [{ id: 'kp.1' }, { id: 'kp.2' }], trails: [], openings: [],
  },
  prompt: { version: 1, system: 'Você é um treinador de xadrez (instruções).', user_prefix: 'Resumo das estatísticas.', max_tips: 5 },
  destination: { provider: 'anthropic', model: 'claude-sonnet-5-5', host: 'api.anthropic.com', local: false, via_proxy: false },
}

const BATCH: TipBatch = {
  id: 3, created_at: '2026-12-09T14:31:12Z', provider: 'anthropic', model: 'claude-sonnet-5-5',
  prompt_version: 1, summary_hash: SUMMARY.hash, time_class: null, outdated: false,
}
const TIP: Tip = {
  id: 21, position: 1, title: 'Cuidado com peças soltas no meio-jogo',
  explanation: 'Em 56% dos seus erros o lance foi no meio-jogo.', priority: 'high', feedback: null,
  sources: [
    { key: 'phase.middlegame', stat: { id: 'phase.middlegame', errors: 185, share_of_errors: 0.5606 } },
    { key: 'trail.middlegame.hanging', stat: { id: 'trail.middlegame.hanging', puzzles: 18, avg_loss_per_error: 27.4 } },
  ],
  action: { type: 'open_trail', label: 'Treinar: meio-jogo · peça pendurada', target: { phase: 'middlegame', theme: 'hanging' } },
}
const TIP2: Tip = {
  ...TIP, id: 22, position: 2, title: 'Estude a Siciliana', priority: 'medium',
  sources: [{ key: 'opening.black.sicilian-defense', stat: { id: 'opening.black.sicilian-defense', family: 'Sicilian Defense', games: 38, score: 0.4868 } }],
  action: { type: 'open_opening', label: 'Ver na árvore: Sicilian Defense', target: { color: 'black', line: [{ uci: 'e2e4', san: 'e4' }, { uci: 'c7c5', san: 'c5' }] } },
}
const TIP3: Tip = {
  ...TIP, id: 23, position: 3, title: 'Reveja a posição do lance 3', priority: 'low',
  sources: [{ key: 'kp.1', stat: { id: 'kp.1', played: { san: 'Nf6', uci: 'g8f6' }, best: { san: 'g6', uci: 'g7g6' }, loss: 51.8 } }],
  action: { type: 'open_position', label: 'Ver o lance 3 da partida', target: { game_id: 481, ply: 6 } },
}
const LIST: TipsList = { batch: BATCH, tips: [TIP, TIP2, TIP3], generation: IDLE }

interface Call { method: string; path: string; params: URLSearchParams; body: any }
type Handler = (call: Call) => unknown

interface World { status: TipsStatus; list: TipsList; summary: TipsSummary }

function stubApi(world: Partial<World> = {}, handler: Handler = () => undefined) {
  const state: World = { status: LOCAL, list: LIST, summary: SUMMARY, ...world }
  const calls: Call[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = new URL(String(input), 'http://localhost')
      const call: Call = {
        method: init?.method ?? 'GET', path: url.pathname, params: url.searchParams,
        body: init?.body ? JSON.parse(String(init.body)) : undefined,
      }
      calls.push(call)
      const custom = await handler(call)
      if (custom instanceof Response) return custom
      if (custom !== undefined) return json(custom)
      if (call.path === '/api/health') return json({ status: 'ok', username: 'alice' })
      if (call.path === '/api/tips/status') return json(state.status)
      if (call.path === '/api/tips/summary') return json(state.summary)
      if (call.path === '/api/tips/batches')
        return json({ batches: [{ ...BATCH, tips: 3, useful: 1, dismissed: 0 }, { ...BATCH, id: 2, tips: 4, useful: 0, dismissed: 1, time_class: 'rapid' }] })
      if (call.path === '/api/tips') return json(state.list)
      throw new Error(`Unexpected request: ${call.method} ${call.path}`)
    }),
  )
  return { calls, state }
}

let location = ''
let navigate: ReturnType<typeof useNavigate>
function Probe() {
  const current = useLocation()
  navigate = useNavigate()
  location = current.pathname + current.search
  return null
}
function renderApp(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
      <Probe />
    </MemoryRouter>,
  )
}
afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})
const posts = (calls: Call[]) => calls.filter((c) => c.method === 'POST')

describe('Dicas: estado do modelo', () => {
  it('desligado: explica como ligar no .env, sem segredo, e o botão não gera', async () => {
    const { calls } = stubApi({ status: OFF, list: { batch: null, tips: [], generation: IDLE } })
    renderApp('/dicas')
    expect(await screen.findByText('Desligado')).toBeInTheDocument()
    expect(screen.getByText(/Defina LLM_PROVIDER no .env/)).toBeInTheDocument()
    const example = screen.getByLabelText('Exemplos de configuração do .env')
    expect(example).toHaveTextContent('LLM_PROVIDER=openai_compat')
    expect(example).toHaveTextContent('LLM_API_KEY=cole-a-sua-chave-aqui')
    const generate = screen.getByRole('button', { name: 'Gerar dicas' })
    expect(generate).toHaveAttribute('aria-disabled', 'true')
    fireEvent.click(generate)
    expect(posts(calls)).toHaveLength(0)
  })

  it('configuração incompleta não se passa por desligado e diz o que falta', async () => {
    stubApi({ status: { ...OFF, provider: 'openai_compat', problem: 'missing_model', problem_message: 'Defina LLM_MODEL no .env.' } })
    renderApp('/dicas')
    expect(await screen.findByText('Configuração a corrigir')).toBeInTheDocument()
    expect(screen.getByText('Defina LLM_MODEL no .env.')).toBeInTheDocument()
    expect(screen.queryByText('Desligado')).not.toBeInTheDocument()
  })

  it('ligado: provedor, modelo, destino e chave (sem mostrá-la)', async () => {
    stubApi({ status: { ...EXTERNAL, api_key_set: true } })
    renderApp('/dicas')
    expect(await screen.findByText('Ligado')).toBeInTheDocument()
    const card = screen.getByRole('region', { name: 'Modelo de linguagem' })
    expect(card).toHaveTextContent('Anthropic')
    expect(card).toHaveTextContent('claude-sonnet-5-5')
    expect(card).toHaveTextContent('Fora desta máquina: api.anthropic.com')
    expect(card).toHaveTextContent('Configurada (nunca é exibida)')
    expect(card).toHaveTextContent('Até 5 dicas')
  })

  it('modelo local sem chave diz que é opcional', async () => {
    stubApi()
    renderApp('/dicas')
    const card = await screen.findByRole('region', { name: 'Modelo de linguagem' })
    expect(card).toHaveTextContent('Esta máquina (localhost)')
    expect(card).toHaveTextContent('opcional em modelo local')
  })
})

describe('Dicas: gerar', () => {
  it('destino local gera sem confirmação, acompanha a geração e mostra o lote novo', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    let generation: TipsGeneration = IDLE
    let list: TipsList = { batch: null, tips: [], generation: IDLE }
    const { calls } = stubApi({}, (call) => {
      if (call.path === '/api/tips/status') return { ...LOCAL, generation }
      if (call.path === '/api/tips') return list
      if (call.path === '/api/tips/generate') {
        generation = RUNNING
        return json({ reused: false, batch: null, generation: RUNNING }, 202)
      }
      return undefined
    })
    renderApp('/dicas')
    fireEvent.click(await screen.findByRole('button', { name: 'Gerar dicas' }))
    expect(await screen.findByText('Gerando as dicas…')).toBeInTheDocument()
    expect(posts(calls)).toHaveLength(1)
    expect(posts(calls)[0].body).toEqual({})
    expect(screen.getByText(/Esperando a resposta do modelo/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Gerando…' })).toHaveAttribute('aria-disabled', 'true')

    generation = { ...IDLE, started_at: RUNNING.started_at, finished_at: '2026-12-09T14:32:00Z', result: { outcome: 'saved', batch: 3, tips: 3, discarded: [{ reason: 'unknown_source', title: 'Dica inventada' }], retried: false } }
    list = LIST
    await act(() => vi.advanceTimersByTimeAsync(3100))
    expect(await screen.findByText('Dicas geradas')).toBeInTheDocument()
    expect(await screen.findByText(TIP.title)).toBeInTheDocument()
    expect(screen.getByText(/1 dica descartada pela verificação/)).toBeInTheDocument()
  })

  it('destino externo pede confirmação e só envia depois, com hash e confirm_send', async () => {
    const { calls } = stubApi({ status: EXTERNAL }, (call) =>
      call.path === '/api/tips/generate' ? json({ reused: false, batch: null, generation: RUNNING }, 202) : undefined,
    )
    renderApp('/dicas')
    const generate = await screen.findByRole('button', { name: 'Gerar dicas' })
    fireEvent.click(generate)
    const dialog = await screen.findByRole('region', { name: 'Confirmar o envio' })
    expect(dialog).toHaveTextContent('api.anthropic.com')
    expect(dialog).toHaveTextContent('fora desta máquina')
    expect(await within(dialog).findByText(/cerca de 3\.120 tokens/)).toBeInTheDocument()
    expect(dialog).toHaveTextContent('2 posições-chave')
    expect(within(dialog).getByRole('link', { name: 'Ver exatamente o que será enviado' })).toHaveAttribute('href', '/dicas?view=audit')
    expect(posts(calls)).toHaveLength(0)
    expect(screen.getByRole('heading', { name: 'Confirmar o envio' })).toHaveFocus()

    fireEvent.click(within(dialog).getByRole('button', { name: 'Enviar e gerar dicas' }))
    await waitFor(() => expect(posts(calls)).toHaveLength(1))
    expect(posts(calls)[0].body).toEqual({ confirm_send: true, summary_hash: SUMMARY.hash })
  })

  it('cancelar a confirmação não envia nada e devolve o foco ao botão', async () => {
    const { calls } = stubApi({ status: EXTERNAL })
    renderApp('/dicas')
    const generate = await screen.findByRole('button', { name: 'Gerar dicas' })
    fireEvent.click(generate)
    const dialog = await screen.findByRole('region', { name: 'Confirmar o envio' })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Cancelar' }))
    await waitFor(() => expect(screen.queryByRole('region', { name: 'Confirmar o envio' })).not.toBeInTheDocument())
    await waitFor(() => expect(generate).toHaveFocus())
    expect(posts(calls)).toHaveLength(0)
  })

  it('não deixa confirmar enquanto o resumo não chegou nem quando não há partida analisada', async () => {
    const { calls } = stubApi({ status: EXTERNAL, summary: { ...SUMMARY, empty: true, reason: 'no_analyzed_games' } })
    renderApp('/dicas')
    fireEvent.click(await screen.findByRole('button', { name: 'Gerar dicas' }))
    const dialog = await screen.findByRole('region', { name: 'Confirmar o envio' })
    await within(dialog).findByText(/Você ainda não tem partidas analisadas/)
    const confirm = within(dialog).getByRole('button', { name: 'Enviar e gerar dicas' })
    expect(confirm).toHaveAttribute('aria-disabled', 'true')
    fireEvent.click(confirm)
    expect(posts(calls)).toHaveLength(0)
  })

  it('409 summary_changed pede para conferir o resumo novo antes de enviar', async () => {
    let first = true
    const { calls } = stubApi({ status: EXTERNAL }, (call) => {
      if (call.path !== '/api/tips/generate') return undefined
      if (first) {
        first = false
        return apiError('summary_changed', 'O resumo mudou.')
      }
      return json({ reused: false, batch: null, generation: RUNNING }, 202)
    })
    renderApp('/dicas')
    fireEvent.click(await screen.findByRole('button', { name: 'Gerar dicas' }))
    const dialog = await screen.findByRole('region', { name: 'Confirmar o envio' })
    await within(dialog).findByText(/cerca de 3\.120 tokens/)
    fireEvent.click(within(dialog).getByRole('button', { name: 'Enviar e gerar dicas' }))
    expect(await screen.findByText('O resumo mudou desde que você o conferiu')).toBeInTheDocument()
    // A confirmação continua aberta e refaz a consulta do resumo.
    await waitFor(() => expect(calls.filter((c) => c.path === '/api/tips/summary').length).toBeGreaterThan(1))
    expect(screen.getByRole('region', { name: 'Confirmar o envio' })).toBeInTheDocument()
    expect(posts(calls)).toHaveLength(1)
  })

  it('409 summary_empty e llm_not_configured têm mensagem própria', async () => {
    stubApi({}, (call) => (call.path === '/api/tips/generate' ? apiError('summary_empty', 'Nenhuma partida analisada.') : undefined))
    const view = renderApp('/dicas')
    fireEvent.click(await screen.findByRole('button', { name: 'Gerar dicas' }))
    expect(await screen.findByText('Ainda não há partidas analisadas')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Ir ao Painel' })).toHaveAttribute('href', '/')
    view.unmount()

    stubApi({}, (call) => (call.path === '/api/tips/generate' ? apiError('llm_not_configured', 'Defina LLM_MODEL no .env.') : undefined))
    renderApp('/dicas')
    fireEvent.click(await screen.findByRole('button', { name: 'Gerar dicas' }))
    expect(await screen.findByText('O modelo não está configurado')).toBeInTheDocument()
  })

  it('lote reaproveitado avisa que nada foi enviado, abre o lote e permite forçar um novo', async () => {
    const previous: TipsGeneration = { ...IDLE, finished_at: '2026-12-09T14:00:00Z', result: { outcome: 'saved', batch: 3, tips: 3, discarded: [], retried: false } }
    const { calls } = stubApi({ status: { ...LOCAL, generation: previous } }, (call) =>
      call.path === '/api/tips/generate' ? { reused: true, batch: 3, generation: previous } : undefined,
    )
    renderApp('/dicas')
    fireEvent.click(await screen.findByRole('button', { name: 'Gerar dicas' }))
    expect(await screen.findByText('Nada mudou desde a última geração')).toBeInTheDocument()
    expect(screen.getByText(/nada foi enviado ao provedor/)).toBeInTheDocument()
    // O resultado da geração anterior (que o servidor ainda guarda) não pode parecer uma geração nova.
    expect(screen.queryByText('Dicas geradas')).not.toBeInTheDocument()
    await waitFor(() => expect(location).toBe('/dicas?batch=3'))
    fireEvent.click(screen.getByRole('button', { name: 'Gerar um lote novo mesmo assim' }))
    await waitFor(() => expect(posts(calls)).toHaveLength(2))
    expect(posts(calls)[1].body).toEqual({ force: true })
  })

  it('manda o filtro de controle de tempo e o guarda na URL', async () => {
    const { calls } = stubApi({}, (call) =>
      call.path === '/api/tips/generate' ? json({ reused: false, batch: null, generation: RUNNING }, 202) : undefined,
    )
    renderApp('/dicas')
    fireEvent.change(await screen.findByLabelText('Partidas consideradas'), { target: { value: 'rapid' } })
    await waitFor(() => expect(location).toBe('/dicas?time_class=rapid'))
    fireEvent.click(screen.getByRole('button', { name: 'Gerar dicas' }))
    await waitFor(() => expect(posts(calls)).toHaveLength(1))
    expect(posts(calls)[0].body).toEqual({ time_class: 'rapid' })
  })

  it.each([
    ['provider_unreachable', 'Não foi possível falar com o provedor', /servidor do modelo está ligado/, true],
    ['provider_timeout', 'O provedor demorou demais para responder', /LLM_TIMEOUT_SECONDS/, true],
    ['provider_auth', 'O provedor recusou a chave', /LLM_API_KEY/, false],
    ['provider_error', 'O provedor devolveu um erro', /limite de uso/, true],
    ['provider_truncated', 'A resposta do modelo foi cortada no limite de tokens', /LLM_MAX_OUTPUT_TOKENS/, false],
    ['provider_refused', 'O provedor recusou responder', /outro modelo ou outro provedor/, false],
    ['invalid_response', 'A resposta do modelo não veio no formato esperado', /duas vezes/, true],
    ['no_valid_tips', 'Nenhuma dica do modelo passou na verificação', /descartadas/, true],
    ['internal_error', 'Falha inesperada ao gerar as dicas', /registro \(log\)/, true],
  ] as const)('falha %s mostra o motivo e as dicas salvas; "tentar de novo" só quando repetir adianta', async (error, title, help, retry) => {
    const { calls } = stubApi({ status: { ...LOCAL, generation: { ...IDLE, state: 'failed', error, message: 'Mensagem do servidor.' } } }, (call) =>
      call.path === '/api/tips/generate' ? json({ reused: false, batch: null, generation: RUNNING }, 202) : undefined,
    )
    renderApp('/dicas')
    expect(await screen.findByText(title)).toBeInTheDocument()
    expect(screen.getByText('Mensagem do servidor.')).toBeInTheDocument()
    expect(screen.getByText(help)).toBeInTheDocument()
    expect(screen.getByText(/dicas já salvas continuam disponíveis/)).toBeInTheDocument()
    expect(await screen.findByText(TIP.title)).toBeInTheDocument()
    if (!retry) {
      expect(screen.queryByRole('button', { name: 'Tentar de novo' })).not.toBeInTheDocument()
      return
    }
    fireEvent.click(screen.getByRole('button', { name: 'Tentar de novo' }))
    await waitFor(() => expect(posts(calls)).toHaveLength(1))
  })

  it('com a conexão caindo durante a geração continua tentando com recuo e avisa; ao voltar, limpa o aviso', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    let mode: 'ok' | 'down' = 'ok'
    let generation: TipsGeneration = RUNNING
    const { calls } = stubApi({}, (call) => {
      if (call.path !== '/api/tips/status') return undefined
      if (mode === 'down') throw new TypeError('Failed to fetch')
      return { ...LOCAL, generation }
    })
    const count = () => calls.filter((c) => c.path === '/api/tips/status').length
    renderApp('/dicas')
    expect(await screen.findByText('Gerando as dicas…')).toBeInTheDocument()
    expect(screen.getByText(/Esta tela se atualiza sozinha/)).toBeInTheDocument()

    mode = 'down'
    await act(() => vi.advanceTimersByTimeAsync(3100))
    expect(await screen.findByText('Sem conexão com o servidor')).toBeInTheDocument()
    expect(screen.queryByText(/Esta tela se atualiza sozinha/)).not.toBeInTheDocument()
    const n = count()
    await act(() => vi.advanceTimersByTimeAsync(3100))
    expect(count()).toBe(n + 1)
    await act(() => vi.advanceTimersByTimeAsync(4000))
    expect(count()).toBe(n + 1) // o segundo recuo é de 6 s
    await act(() => vi.advanceTimersByTimeAsync(2500))
    expect(count()).toBe(n + 2)

    mode = 'ok'
    generation = { ...IDLE, started_at: RUNNING.started_at, finished_at: '2026-12-09T14:32:00Z', result: { outcome: 'saved', batch: 3, tips: 3, discarded: [], retried: false } }
    await act(() => vi.advanceTimersByTimeAsync(13_000))
    await waitFor(() => expect(screen.queryByText('Sem conexão com o servidor')).not.toBeInTheDocument())
    // Esta tela não iniciou a geração: não a anuncia como sua, só informa a última.
    expect(await screen.findByText(/Última geração neste servidor/)).toBeInTheDocument()
    expect(screen.queryByText('Dicas geradas')).not.toBeInTheDocument()
  })

  it('uma consulta que falha fora da geração também recomeça sozinha e avisa', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    let down = false
    const { calls } = stubApi({}, (call) => {
      if (call.path === '/api/tips/generate') {
        down = true // o servidor cai logo depois de aceitar o pedido
        return json({ reused: false, batch: null, generation: RUNNING }, 202)
      }
      if (call.path === '/api/tips/status' && down) throw new TypeError('Failed to fetch')
      return undefined
    })
    renderApp('/dicas')
    fireEvent.click(await screen.findByRole('button', { name: 'Gerar dicas' }))
    expect(await screen.findByText('Sem conexão com o servidor')).toBeInTheDocument()
    down = false
    const before = calls.filter((c) => c.path === '/api/tips/status').length
    await act(() => vi.advanceTimersByTimeAsync(3100))
    await waitFor(() => expect(screen.queryByText('Sem conexão com o servidor')).not.toBeInTheDocument())
    expect(calls.filter((c) => c.path === '/api/tips/status').length).toBeGreaterThan(before)
  })

  it('para de consultar quando a geração acaba', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const { calls } = stubApi({ status: LOCAL })
    renderApp('/dicas')
    await screen.findByText('Ligado')
    const before = calls.filter((c) => c.path === '/api/tips/status').length
    await act(() => vi.advanceTimersByTimeAsync(20_000))
    expect(calls.filter((c) => c.path === '/api/tips/status').length).toBe(before)
  })
})

describe('Dicas: lista', () => {
  it('mostra título, explicação, prioridade, números de origem e ações com URLs reais', async () => {
    stubApi()
    renderApp('/dicas')
    const list = await screen.findByRole('list', { name: 'Dicas do lote 3' })
    const items = Array.from(list.querySelectorAll<HTMLElement>(':scope > li'))
    expect(items).toHaveLength(3)
    expect(items[0]).toHaveTextContent(TIP.title)
    expect(items[0]).toHaveTextContent('Prioridade alta')
    expect(items[0]).toHaveTextContent('Fase: Meio-jogo')
    expect(items[0]).toHaveTextContent('Erros: 185')
    expect(items[0]).toHaveTextContent('Parte dos seus erros: 56,06%')
    expect(items[0]).toHaveTextContent('Trilha: Peça pendurada · Meio-jogo')
    expect(items[0]).toHaveTextContent('Perda média por erro (pontos): 27,4')
    expect(within(items[0]).getByRole('link', { name: 'Treinar: meio-jogo · peça pendurada' })).toHaveAttribute('href', '/treino?view=map&phase=middlegame&theme=hanging')
    expect(within(items[1]).getByRole('link', { name: 'Ver na árvore: Sicilian Defense' })).toHaveAttribute('href', '/aberturas?color=black&line=e2e4%2Cc7c5')
    expect(items[1]).toHaveTextContent('Abertura (pretas): Sicilian Defense')
    expect(within(items[2]).getByRole('link', { name: 'Ver o lance 3 da partida' })).toHaveAttribute('href', '/partidas/481?ply=6')
    expect(items[2]).toHaveTextContent('Lance jogado: Nf6')
  })

  it('marcar como útil envia PATCH, usa aria-disabled enquanto envia e alterna', async () => {
    let release: (r: Response) => void = () => undefined
    const { calls } = stubApi({}, (call) => {
      if (call.method !== 'PATCH') return undefined
      return new Promise<Response>((resolve) => (release = resolve)) as unknown as Response
    })
    renderApp('/dicas')
    const first = (await screen.findByRole('list', { name: 'Dicas do lote 3' })).querySelector<HTMLElement>(':scope > li')!
    const useful = within(first).getByRole('button', { name: /^Foi útil: / })
    expect(useful).toHaveAttribute('aria-pressed', 'false')
    useful.focus()
    fireEvent.click(useful)
    await waitFor(() => expect(useful).toHaveAttribute('aria-disabled', 'true'))
    expect(useful).toHaveFocus()
    fireEvent.click(useful) // clique repetido enquanto envia: ignorado
    expect(calls.filter((c) => c.method === 'PATCH')).toHaveLength(1)
    expect(calls.find((c) => c.method === 'PATCH')!.path).toBe('/api/tips/21')
    expect(calls.find((c) => c.method === 'PATCH')!.body).toEqual({ feedback: 'useful' })
    await act(async () => release(json({ ...TIP, feedback: 'useful' })))
    const done = await within(first).findByRole('button', { name: /^Marcada como útil: / })
    expect(done).toHaveAttribute('aria-pressed', 'true')
    expect(done).not.toHaveAttribute('aria-disabled', 'true')
  })

  it('dispensar esconde a dica com "Desfazer" no foco; desfazer limpa o voto', async () => {
    const { calls } = stubApi({}, (call) => {
      if (call.method !== 'PATCH') return undefined
      return { ...TIP, feedback: call.body.feedback }
    })
    renderApp('/dicas')
    const first = (await screen.findByRole('list', { name: 'Dicas do lote 3' })).querySelector<HTMLElement>(':scope > li')!
    fireEvent.click(within(first).getByRole('button', { name: /^Dispensar: / }))
    const undo = await screen.findByRole('button', { name: 'Desfazer' })
    await waitFor(() => expect(undo).toHaveFocus())
    expect(screen.getByText(/Dica dispensada/)).toBeInTheDocument()
    fireEvent.click(undo)
    await waitFor(() => expect(screen.getAllByRole('button', { name: /^Dispensar: / })).toHaveLength(3))
    expect(calls.filter((c) => c.method === 'PATCH').map((c) => c.body)).toEqual([{ feedback: 'dismissed' }, { feedback: null }])
  })

  it('o voto salvo vale para o filtro sem recarregar: dispensar e depois ver em "Dispensadas" e "Ativas"', async () => {
    stubApi({}, (call) => (call.method === 'PATCH' ? { ...TIP, feedback: call.body.feedback } : undefined))
    renderApp('/dicas')
    const first = (await screen.findByRole('list', { name: 'Dicas do lote 3' })).querySelector<HTMLElement>(':scope > li')!
    fireEvent.click(within(first).getByRole('button', { name: /^Dispensar: / }))
    await screen.findByRole('button', { name: 'Desfazer' })

    fireEvent.change(screen.getByLabelText('Mostrar'), { target: { value: 'dismissed' } })
    const card = (await screen.findByText(TIP.title)).closest('li')!
    expect(within(card).getByRole('button', { name: /^Voltar a mostrar: / })).toBeInTheDocument()
    fireEvent.click(within(card).getByRole('button', { name: /^Voltar a mostrar: / }))
    await within(card).findByRole('button', { name: /^Dispensar: / })

    fireEvent.change(screen.getByLabelText('Mostrar'), { target: { value: 'active' } })
    expect(await screen.findByText(TIP.title)).toBeInTheDocument()
    expect(screen.queryByText(/dispensada está escondida/)).not.toBeInTheDocument()
  })

  it('dicas dispensadas ficam escondidas por padrão e o filtro vai para a URL', async () => {
    stubApi({ list: { ...LIST, tips: [TIP, { ...TIP2, feedback: 'dismissed' }, TIP3] } })
    renderApp('/dicas')
    await screen.findByRole('list', { name: 'Dicas do lote 3' })
    expect(screen.queryByText(TIP2.title)).not.toBeInTheDocument()
    expect(screen.getByText(/1 dica dispensada está escondida/)).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Mostrar'), { target: { value: 'dismissed' } })
    await waitFor(() => expect(location).toBe('/dicas?show=dismissed'))
    expect(await screen.findByText(TIP2.title)).toBeInTheDocument()
    expect(screen.queryByText(TIP.title)).not.toBeInTheDocument()
  })

  it('erro ao marcar mostra a mensagem e deixa tentar de novo', async () => {
    stubApi({}, (call) => (call.method === 'PATCH' ? apiError('tip_not_found', 'Dica não encontrada.', 404) : undefined))
    renderApp('/dicas')
    const first = (await screen.findByRole('list', { name: 'Dicas do lote 3' })).querySelector<HTMLElement>(':scope > li')!
    fireEvent.click(within(first).getByRole('button', { name: /^Foi útil: / }))
    expect(await within(first).findByRole('alert')).toHaveTextContent('Dica não encontrada.')
    expect(within(first).getByRole('button', { name: /^Foi útil: / })).not.toHaveAttribute('aria-disabled', 'true')
  })

  it('ação com destino fora do contrato não vira link', async () => {
    stubApi({ list: { ...LIST, tips: [{ ...TIP, action: { type: 'open_position', label: 'Ver', target: { game_id: 'x', ply: 6 } } as never }] } })
    renderApp('/dicas')
    const item = (await screen.findByRole('list', { name: 'Dicas do lote 3' })).querySelector<HTMLElement>(':scope > li')!
    expect(within(item).queryByRole('link', { name: 'Ver' })).not.toBeInTheDocument()
  })

  it('lote desatualizado avisa sem gerar sozinho', async () => {
    const { calls } = stubApi({ list: { ...LIST, batch: { ...BATCH, outdated: true } } })
    renderApp('/dicas')
    expect(await screen.findByText('Estas dicas estão desatualizadas')).toBeInTheDocument()
    expect(posts(calls)).toHaveLength(0)
  })

  it('sem nenhum lote: com partidas analisadas convida a gerar; sem partidas analisadas leva ao Painel', async () => {
    stubApi({ list: { batch: null, tips: [], generation: IDLE } })
    const view = renderApp('/dicas')
    expect(await screen.findByText(/Você ainda não gerou dicas/)).toBeInTheDocument()
    view.unmount()

    stubApi({ list: { batch: null, tips: [], generation: IDLE }, summary: { ...SUMMARY, empty: true, reason: 'no_analyzed_games' } })
    renderApp('/dicas')
    expect(await screen.findByText(/Você ainda não tem partidas analisadas/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Ir ao Painel para sincronizar e analisar' })).toHaveAttribute('href', '/')
  })

  it('erro da API mostra a mensagem com "Tentar de novo"', async () => {
    let fail = true
    stubApi({}, (call) => (call.path === '/api/tips' && fail ? apiError('internal_error', 'Deu ruim.', 500) : undefined))
    renderApp('/dicas')
    expect(await screen.findByText('Não foi possível carregar as dicas')).toBeInTheDocument()
    fail = false
    fireEvent.click(screen.getAllByRole('button', { name: 'Tentar de novo' })[0])
    expect(await screen.findByText(TIP.title)).toBeInTheDocument()
  })
})

describe('Dicas: lote na URL, auditoria e histórico', () => {
  it('o lote da URL é pedido à API; lote inexistente é explicado; id inválido é ignorado', async () => {
    const { calls } = stubApi({}, (call) =>
      call.path === '/api/tips' && call.params.get('batch') === '99' ? apiError('batch_not_found', 'Lote não encontrado.', 404) : undefined,
    )
    const view = renderApp('/dicas?batch=2')
    await screen.findByText(TIP.title)
    expect(calls.find((c) => c.path === '/api/tips')!.params.get('batch')).toBe('2')
    view.unmount()

    renderApp('/dicas?batch=99')
    expect(await screen.findByText('Lote não encontrado')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Ver o lote mais recente' })).toHaveAttribute('href', '/dicas')
    expect(readTipsParams(new URLSearchParams('batch=abc&show=zzz&view=x&time_class=k'))).toEqual({ view: 'tips', batch: null, timeClass: null, show: 'active' })
  })

  it('resposta atrasada de outro lote não sobrescreve o lote atual', async () => {
    let releaseOld: (r: Response) => void = () => undefined
    stubApi({}, (call) => {
      if (call.path === '/api/tips' && call.params.get('batch') === '2')
        return new Promise<Response>((resolve) => (releaseOld = resolve)) as unknown as Response
      if (call.path === '/api/tips' && call.params.get('batch') === '3') return { ...LIST, batch: { ...BATCH, id: 3 }, tips: [TIP3] }
      return undefined
    })
    renderApp('/dicas?batch=2')
    await screen.findByText('Ligado')
    act(() => navigate('/dicas?batch=3'))
    expect(await screen.findByText(TIP3.title)).toBeInTheDocument()
    await act(async () => releaseOld(json({ ...LIST, batch: { ...BATCH, id: 2 }, tips: [TIP] })))
    expect(screen.queryByText(TIP.title)).not.toBeInTheDocument()
    expect(screen.getByText(TIP3.title)).toBeInTheDocument()
  })

  it('auditoria mostra destino, tamanho, hash, o que sai e o que nunca sai, sem chamar o modelo', async () => {
    const { calls } = stubApi({ status: EXTERNAL })
    renderApp('/dicas?view=audit')
    expect(await screen.findByText(SUMMARY.hash)).toBeInTheDocument()
    expect(screen.getByText(/cerca de 3\.120 tokens/)).toBeInTheDocument()
    expect(screen.getAllByText(/Fora desta máquina: api\.anthropic\.com/).length).toBeGreaterThan(0)
    expect(screen.getByText(/2 posições-chave: o tabuleiro/)).toBeInTheDocument()
    expect(screen.getByText('O que nunca sai')).toBeInTheDocument()
    expect(screen.getByText(/O seu nome de usuário no Chess\.com/)).toBeInTheDocument()
    expect(screen.getByLabelText('Instruções enviadas ao modelo')).toHaveTextContent('Você é um treinador de xadrez')
    expect(screen.getByLabelText('Resumo em JSON, formatado para leitura')).toHaveTextContent('Resumo das estatísticas.')
    expect(screen.getByLabelText('Resumo em JSON, formatado para leitura')).toHaveTextContent('"analyzed_games": 100')
    expect(posts(calls)).toHaveLength(0)
    expect(calls.find((c) => c.path === '/api/tips/summary')!.params.has('time_class')).toBe(false)
  })

  it('auditoria funciona com o modelo desligado e respeita o filtro de controle de tempo', async () => {
    const { calls } = stubApi({ status: OFF })
    renderApp('/dicas?view=audit&time_class=blitz')
    expect(await screen.findByText(SUMMARY.hash)).toBeInTheDocument()
    expect(screen.getByText(/Nenhum provedor está ligado/)).toBeInTheDocument()
    expect(calls.find((c) => c.path === '/api/tips/summary')!.params.get('time_class')).toBe('blitz')
  })

  it('auditoria sem partida analisada explica e leva ao Painel', async () => {
    stubApi({ summary: { ...SUMMARY, empty: true, reason: 'no_analyzed_games' } })
    renderApp('/dicas?view=audit')
    expect(await screen.findByRole('link', { name: 'Ir ao Painel para sincronizar e analisar' })).toBeInTheDocument()
  })

  it('histórico lista os lotes com contagens e leva a cada um pela URL', async () => {
    stubApi()
    renderApp('/dicas?view=history')
    const list = await screen.findByRole('list', { name: 'Lotes de dicas' })
    const rows = within(list).getAllByRole('listitem')
    expect(rows).toHaveLength(2)
    expect(rows[0]).toHaveTextContent('Lote 3 (mais recente)')
    expect(rows[0]).toHaveTextContent('3 dicas · 1 útil')
    expect(rows[1]).toHaveTextContent('4 dicas · 1 dispensada')
    expect(rows[1]).toHaveTextContent('Rápida')
    expect(within(rows[1]).getByRole('link', { name: 'Lote 2' })).toHaveAttribute('href', '/dicas?batch=2')
    expect(within(rows[0]).getByRole('link', { name: /Lote 3/ })).toHaveAttribute('href', '/dicas')
    expect(rows[0]).toHaveAttribute('aria-current', 'true')
  })

  it('as abas ficam na URL e Voltar volta à anterior', async () => {
    stubApi()
    renderApp('/dicas')
    fireEvent.click(await screen.findByRole('link', { name: 'Histórico' }))
    await screen.findByRole('list', { name: 'Lotes de dicas' })
    expect(location).toBe('/dicas?view=history')
    act(() => navigate(-1))
    expect(await screen.findByRole('list', { name: 'Dicas do lote 3' })).toBeInTheDocument()
  })
})

describe('Dicas: funções puras e trilha parcial', () => {
  it('actionHref: destinos válidos e inválidos', () => {
    expect(actionHref(null)).toBeNull()
    expect(actionHref({ type: 'open_trail', label: 'x', target: { phase: 'endgame', theme: null } })).toBe('/treino?view=map&phase=endgame')
    expect(actionHref({ type: 'open_trail', label: 'x', target: { phase: null, theme: 'pin' } })).toBe('/treino?view=map&theme=pin')
    expect(actionHref({ type: 'open_trail', label: 'x', target: { phase: null, theme: null } })).toBe('/treino?view=map')
    expect(actionHref({ type: 'open_opening', label: 'x', target: { color: 'white', line: [] } })).toBe('/aberturas?color=white&line=')
    expect(actionHref({ type: 'open_opening', label: 'x', target: { color: 'green' as never, line: [] } })).toBeNull()
    expect(actionHref({ type: 'open_position', label: 'x', target: { game_id: 0, ply: 3 } })).toBeNull()
    expect(actionHref({ type: 'nada' as never, label: 'x', target: {} as never })).toBeNull()
  })

  it('describeStat dá nome e números legíveis', () => {
    expect(describeStat('period.recent', { games: 41, delta: { score: 0.0344, errors_per_game: -0.6 } })).toEqual({
      title: 'Últimos 30 dias',
      facts: [
        { label: 'Partidas', value: '41' },
        { label: 'Mudança no aproveitamento', value: '+3,44 p.p.' },
        { label: 'Mudança nos erros por partida', value: '-0,6' },
      ],
    })
    expect(describeStat('theme.fork', { puzzles: 3, accuracy: 0.55 }).title).toBe('Tema: Garfo')
  })

  it('tipsLink só leva o que difere do padrão', () => {
    expect(tipsLink({})).toBe('/dicas')
    expect(tipsLink({ view: 'audit', batch: 2, timeClass: 'rapid', show: 'all' })).toBe('/dicas?view=audit&batch=2&time_class=rapid&show=all')
  })

  it('o treino aceita só a fase ou só o tema vindos de uma dica', async () => {
    expect(readTrainingParams(new URLSearchParams('view=map&phase=endgame')).trail).toEqual({ phase: 'endgame', theme: null })
    expect(readTrainingParams(new URLSearchParams('view=map&theme=nada')).trail).toBeNull()
    expect(trainingLink({ view: 'map', trail: { phase: null, theme: 'pin' } })).toBe('/treino?view=map&theme=pin')

    const calls: Call[] = []
    vi.stubGlobal('fetch', vi.fn(async (input: RequestInfo | URL) => {
      const url = new URL(String(input), 'http://localhost')
      calls.push({ method: 'GET', path: url.pathname, params: url.searchParams, body: undefined })
      if (url.pathname === '/api/health') return json({ status: 'ok', username: 'alice' })
      return json({
        generation: { state: 'idle', total: 1, pending: 0, error: null, skipped: 0 }, today: '2026-12-09',
        thresholds: { inaccuracy: 5, mistake: 10, blunder: 20 }, total: 0, limit: 20, offset: 0, items: [],
      })
    }))
    renderApp('/treino?view=map&phase=endgame')
    expect(await screen.findByText('Esta trilha ainda não tem puzzles.')).toBeInTheDocument()
    const query = calls.find((c) => c.path === '/api/puzzles')!.params
    expect(query.get('phase')).toBe('endgame')
    expect(query.has('theme')).toBe(false)
    expect(screen.getByRole('heading', { name: 'Final' })).toBeInTheDocument()
  })

  it('dica sem ação (sem destino válido) não tem botão de destino', async () => {
    stubApi({ list: { ...LIST, tips: [{ ...TIP, action: null }] } })
    renderApp('/dicas')
    const item = (await screen.findByRole('list', { name: 'Dicas do lote 3' })).querySelector<HTMLElement>(':scope > li')!
    expect(within(item).queryByRole('link', { name: TIP.action!.label })).not.toBeInTheDocument()
    // Os botões de voto continuam lá.
    expect(within(item).getByRole('button', { name: /^Foi útil: / })).toBeInTheDocument()
    expect(within(item).getByRole('button', { name: /^Dispensar: / })).toBeInTheDocument()
  })
})


describe('Dicas: privacidade, envio e desfechos (revisão da etapa 6)', () => {
  const failed = (over: Partial<TipsGeneration>): TipsStatus => ({
    ...LOCAL,
    generation: { ...IDLE, state: 'failed', error: 'provider_error', message: 'O provedor respondeu 500.', finished_at: 'x', ...over },
  })

  it('diz a verdade sobre datas: só o dia da primeira e da última partida, na confirmação e na auditoria', async () => {
    stubApi({ status: EXTERNAL })
    const view = renderApp('/dicas')
    fireEvent.click(await screen.findByRole('button', { name: 'Gerar dicas' }))
    const dialog = await screen.findByRole('region', { name: 'Confirmar o envio' })
    expect(dialog).toHaveTextContent('só o dia da primeira e da última partida')
    expect(dialog).toHaveTextContent('nenhuma data por partida')
    expect(dialog).not.toHaveTextContent(/datas das partidas/)
    view.unmount()

    stubApi({ status: EXTERNAL })
    renderApp('/dicas?view=audit')
    await screen.findByText('O que nunca sai')
    expect(screen.getByText(/só o dia \(sem hora\) da primeira e da última partida/)).toBeInTheDocument()
    expect(screen.getByText(/Nenhuma partida tem data própria no resumo/)).toBeInTheDocument()
    // Cada item da lista "nunca sai" do contrato está lá.
    for (const item of [/PGN/, /URLs\) e identificadores/, /nome de usuário/, /ratings dos adversários/, /Data e hora de cada partida \(só as datas descritas acima\)/, /caminho do banco/, /Texto livre de terceiros/, /chave do provedor/]) {
      expect(screen.getByText(item)).toBeInTheDocument()
    }
  })

  it('via_proxy: a confirmação, a auditoria e o cartão do modelo avisam que passa por proxy, sem a URL', async () => {
    const viaProxy = { ...EXTERNAL, destination: { host: 'api.anthropic.com', local: false, via_proxy: true } }
    const summary = { ...SUMMARY, destination: { ...SUMMARY.destination!, via_proxy: true } }
    stubApi({ status: viaProxy, summary })
    const view = renderApp('/dicas')
    const card = await screen.findByRole('region', { name: 'Modelo de linguagem' })
    expect(card).toHaveTextContent('passará por um proxy configurado no ambiente do servidor')
    fireEvent.click(screen.getByRole('button', { name: 'Gerar dicas' }))
    const dialog = await screen.findByRole('region', { name: 'Confirmar o envio' })
    expect(dialog).toHaveTextContent('passará por um proxy configurado no ambiente do servidor')
    expect(dialog).not.toHaveTextContent(/http/)
    view.unmount()

    stubApi({ status: viaProxy, summary })
    renderApp('/dicas?view=audit')
    await screen.findByText('O que nunca sai')
    expect(screen.getAllByText(/passará por um proxy configurado/).length).toBeGreaterThan(1)
  })

  it('sem proxy (ou destino local) nada fala de proxy', async () => {
    stubApi({ status: EXTERNAL })
    renderApp('/dicas')
    fireEvent.click(await screen.findByRole('button', { name: 'Gerar dicas' }))
    await screen.findByRole('region', { name: 'Confirmar o envio' })
    expect(screen.queryByText(/proxy/)).not.toBeInTheDocument()
  })

  it('data_may_have_been_sent: false = nada saiu; true = pode ter chegado; null = não afirma', async () => {
    stubApi({ status: failed({ data_may_have_been_sent: false }) })
    let view = renderApp('/dicas')
    expect(await screen.findByText('Nada saiu da sua máquina.')).toBeInTheDocument()
    expect(screen.queryByText(/pode ter chegado/)).not.toBeInTheDocument()
    view.unmount()

    stubApi({ status: failed({ data_may_have_been_sent: true }) })
    view = renderApp('/dicas')
    expect(await screen.findByText('O resumo pode ter chegado ao provedor.')).toBeInTheDocument()
    expect(screen.queryByText(/Nada saiu/)).not.toBeInTheDocument()
    view.unmount()

    stubApi({ status: failed({ data_may_have_been_sent: null }) })
    renderApp('/dicas')
    await screen.findByText('O provedor devolveu um erro')
    expect(screen.queryByText(/Nada saiu|pode ter chegado/)).not.toBeInTheDocument()
  })

  it('não repete a frase quando a mensagem do servidor já a traz', async () => {
    stubApi({ status: failed({ data_may_have_been_sent: true, message: 'Falhou. O resumo pode ter chegado ao provedor.' }) })
    renderApp('/dicas')
    await screen.findByText('O provedor devolveu um erro')
    expect(screen.getAllByText(/pode ter chegado/)).toHaveLength(1)
  })

  it('no_tips é neutro: sem "Tentar de novo", sem "Dicas geradas", com a mensagem do servidor e links', async () => {
    let generation: TipsGeneration = IDLE
    stubApi({}, (call) => {
      if (call.path === '/api/tips/status') return { ...LOCAL, generation }
      if (call.path === '/api/tips/generate') {
        generation = {
          ...IDLE, started_at: RUNNING.started_at, finished_at: '2026-12-09T14:31:00Z',
          message: 'Os dados ainda não sustentam dicas; analise mais partidas.',
          result: { outcome: 'no_tips', batch: null, tips: 0, discarded: [], retried: false },
        }
        return json({ reused: false, batch: null, generation: RUNNING }, 202)
      }
      return undefined
    })
    renderApp('/dicas')
    fireEvent.click(await screen.findByRole('button', { name: 'Gerar dicas' }))
    const notice = (await screen.findByText('Nenhuma dica desta vez')).closest('.notice')!
    expect(notice).toHaveTextContent('Os dados ainda não sustentam dicas; analise mais partidas.')
    expect(notice).toHaveTextContent('Isto não é uma falha')
    expect(notice).toHaveAttribute('role', 'status')
    expect(within(notice as HTMLElement).getByRole('link', { name: 'Ir ao Painel' })).toHaveAttribute('href', '/')
    expect(within(notice as HTMLElement).getByRole('link', { name: 'Ver as partidas' })).toHaveAttribute('href', '/partidas')
    expect(screen.queryByText('Dicas geradas')).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Tentar de novo' })).not.toBeInTheDocument()
  })

  it('reaproveitado (generation neutro) não mostra resultado de geração nem "última geração"', async () => {
    stubApi({}, (call) =>
      call.path === '/api/tips/generate' ? { reused: true, batch: 3, generation: IDLE } : undefined,
    )
    renderApp('/dicas')
    fireEvent.click(await screen.findByRole('button', { name: 'Gerar dicas' }))
    await screen.findByText('Nada mudou desde a última geração')
    expect(screen.queryByText('Dicas geradas')).not.toBeInTheDocument()
    expect(screen.queryByText(/Última geração/)).not.toBeInTheDocument()
  })

  it('insecure_base_url explica o problema e como corrigir', async () => {
    stubApi({
      status: {
        ...OFF, provider: 'openai_compat', problem: 'insecure_base_url',
        problem_message: 'LLM_BASE_URL usa http:// (sem criptografia) com uma chave e um servidor fora desta máquina.',
      },
    })
    renderApp('/dicas')
    expect(await screen.findByText('Configuração a corrigir')).toBeInTheDocument()
    expect(screen.getByText(/sem criptografia/)).toBeInTheDocument()
    expect(screen.getByText(/Troque o endereço por https:\/\//)).toBeInTheDocument()
    expect(screen.queryByLabelText('Exemplos de configuração do .env')).not.toBeInTheDocument()
  })

  it('depois de "Enviar" o foco vai ao aviso "Gerando…" e depois ao resultado', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    let generation: TipsGeneration = IDLE
    stubApi({ status: EXTERNAL }, (call) => {
      if (call.path === '/api/tips/status') return { ...EXTERNAL, generation }
      if (call.path === '/api/tips/generate') {
        generation = RUNNING
        return json({ reused: false, batch: null, generation: RUNNING }, 202)
      }
      return undefined
    })
    renderApp('/dicas')
    fireEvent.click(await screen.findByRole('button', { name: 'Gerar dicas' }))
    const dialog = await screen.findByRole('region', { name: 'Confirmar o envio' })
    await within(dialog).findByText(/cerca de 3\.120 tokens/)
    fireEvent.click(within(dialog).getByRole('button', { name: 'Enviar e gerar dicas' }))
    const running = (await screen.findByText('Gerando as dicas…')).closest('.notice') as HTMLElement
    await waitFor(() => expect(running).toHaveFocus())
    expect(document.body).not.toHaveFocus()

    generation = { ...IDLE, started_at: RUNNING.started_at, finished_at: '2026-12-09T14:32:00Z', result: { outcome: 'saved', batch: 3, tips: 3, discarded: [], retried: false } }
    await act(() => vi.advanceTimersByTimeAsync(3100))
    const done = (await screen.findByText('Dicas geradas')).closest('.notice') as HTMLElement
    await waitFor(() => expect(done).toHaveFocus())
  })

  it('o foco também vai ao erro quando a geração confirmada falha', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    let generation: TipsGeneration = IDLE
    stubApi({ status: EXTERNAL }, (call) => {
      if (call.path === '/api/tips/status') return { ...EXTERNAL, generation }
      if (call.path === '/api/tips/generate') {
        generation = { ...IDLE, state: 'failed', started_at: RUNNING.started_at, finished_at: 'x', error: 'provider_error', message: 'Falhou.', data_may_have_been_sent: true }
        return json({ reused: false, batch: null, generation: RUNNING }, 202)
      }
      return undefined
    })
    renderApp('/dicas')
    fireEvent.click(await screen.findByRole('button', { name: 'Gerar dicas' }))
    const dialog = await screen.findByRole('region', { name: 'Confirmar o envio' })
    await within(dialog).findByText(/cerca de 3\.120 tokens/)
    fireEvent.click(within(dialog).getByRole('button', { name: 'Enviar e gerar dicas' }))
    const error = (await screen.findByText('O provedor devolveu um erro')).closest('.notice') as HTMLElement
    await waitFor(() => expect(error).toHaveFocus())
  })

  it('um 409 depois de confirmar leva o foco à mensagem (o botão que o tinha sumiu)', async () => {
    stubApi({ status: EXTERNAL }, (call) =>
      call.path === '/api/tips/generate' ? apiError('tips_in_progress', 'Já existe uma geração em andamento.') : undefined,
    )
    renderApp('/dicas')
    fireEvent.click(await screen.findByRole('button', { name: 'Gerar dicas' }))
    const dialog = await screen.findByRole('region', { name: 'Confirmar o envio' })
    await within(dialog).findByText(/cerca de 3\.120 tokens/)
    fireEvent.click(within(dialog).getByRole('button', { name: 'Enviar e gerar dicas' }))
    const notice = (await screen.findByText('Já existe uma geração em andamento')).closest('.notice') as HTMLElement
    await waitFor(() => expect(notice).toHaveFocus())
  })

  it('só anuncia "Dicas geradas" para a geração que esta tela iniciou', async () => {
    stubApi({ status: { ...LOCAL, generation: { ...IDLE, started_at: '2026-12-09T10:00:00Z', finished_at: '2026-12-09T10:01:00Z', result: { outcome: 'saved', batch: 3, tips: 3, discarded: [], retried: false } } } })
    renderApp('/dicas')
    expect(await screen.findByText(/Última geração neste servidor/)).toBeInTheDocument()
    expect(screen.queryByText('Dicas geradas')).not.toBeInTheDocument()
  })
})

describe('Dicas: correções da QA (B5 a D6)', () => {
  const SAVED = (batch: number): TipsGeneration => ({
    ...IDLE, started_at: RUNNING.started_at, finished_at: '2026-12-09T14:32:00Z',
    result: { outcome: 'saved', batch, tips: 3, discarded: [], retried: false },
  })

  it('B5: com um lote fixo na URL, "gerar lote novo" leva a URL e a lista para o lote novo', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    let generation: TipsGeneration = IDLE
    const { calls } = stubApi({}, (call) => {
      if (call.path === '/api/tips/status') return { ...LOCAL, generation }
      if (call.path === '/api/tips/generate') {
        if (call.body?.force) {
          generation = RUNNING
          return json({ reused: false, batch: null, generation: RUNNING }, 202)
        }
        return { reused: true, batch: 3, generation: IDLE }
      }
      return undefined
    })
    renderApp('/dicas')
    fireEvent.click(await screen.findByRole('button', { name: 'Gerar dicas' }))
    await waitFor(() => expect(location).toBe('/dicas?batch=3'))
    fireEvent.click(await screen.findByRole('button', { name: 'Gerar um lote novo mesmo assim' }))
    await screen.findByText('Gerando as dicas…')
    generation = SAVED(4)
    await act(() => vi.advanceTimersByTimeAsync(3100))
    await screen.findByText('Dicas geradas')
    await waitFor(() => expect(location).toBe('/dicas?batch=4'))
    await waitFor(() => expect(calls.some((c) => c.path === '/api/tips' && c.params.get('batch') === '4')).toBe(true))
  })

  it('B5: sem lote fixo na URL, gerar não mexe na URL', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    let generation: TipsGeneration = IDLE
    stubApi({}, (call) => {
      if (call.path === '/api/tips/status') return { ...LOCAL, generation }
      if (call.path === '/api/tips/generate') {
        generation = RUNNING
        return json({ reused: false, batch: null, generation: RUNNING }, 202)
      }
      return undefined
    })
    renderApp('/dicas')
    fireEvent.click(await screen.findByRole('button', { name: 'Gerar dicas' }))
    await screen.findByText('Gerando as dicas…')
    generation = SAVED(4)
    await act(() => vi.advanceTimersByTimeAsync(3100))
    await screen.findByText('Dicas geradas')
    expect(location).toBe('/dicas')
  })

  it('B6: no fluxo local (sem confirmação) o foco vai ao "Gerando…" e depois ao resultado; também ao reaproveitado', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    let generation: TipsGeneration = IDLE
    stubApi({}, (call) => {
      if (call.path === '/api/tips/status') return { ...LOCAL, generation }
      if (call.path === '/api/tips/generate') {
        if (call.body?.force) return { reused: true, batch: 3, generation: IDLE }
        generation = RUNNING
        return json({ reused: false, batch: null, generation: RUNNING }, 202)
      }
      return undefined
    })
    renderApp('/dicas')
    fireEvent.click(await screen.findByRole('button', { name: 'Gerar dicas' }))
    const running = (await screen.findByText('Gerando as dicas…')).closest('.notice') as HTMLElement
    await waitFor(() => expect(running).toHaveFocus())
    generation = SAVED(3)
    await act(() => vi.advanceTimersByTimeAsync(3100))
    const done = (await screen.findByText('Dicas geradas')).closest('.notice') as HTMLElement
    await waitFor(() => expect(done).toHaveFocus())
  })

  it('B6: "Gerar um lote novo mesmo assim" também leva o foco ao "Gerando…"', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    let generation: TipsGeneration = IDLE
    stubApi({}, (call) => {
      if (call.path === '/api/tips/status') return { ...LOCAL, generation }
      if (call.path === '/api/tips/generate') {
        if (call.body?.force) {
          generation = RUNNING
          return json({ reused: false, batch: null, generation: RUNNING }, 202)
        }
        return { reused: true, batch: 3, generation: IDLE }
      }
      return undefined
    })
    renderApp('/dicas')
    fireEvent.click(await screen.findByRole('button', { name: 'Gerar dicas' }))
    const reused = (await screen.findByText('Nada mudou desde a última geração')).closest('.notice') as HTMLElement
    await waitFor(() => expect(reused).toHaveFocus())
    fireEvent.click(screen.getByRole('button', { name: 'Gerar um lote novo mesmo assim' }))
    const running = (await screen.findByText('Gerando as dicas…')).closest('.notice') as HTMLElement
    await waitFor(() => expect(running).toHaveFocus())
    expect(document.body).not.toHaveFocus()
  })

  it('B7: o servidor reinicia durante a geração: avisa que foi interrompida e oferece gerar de novo', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    let generation: TipsGeneration = IDLE
    let down = false
    const { calls } = stubApi({}, (call) => {
      if (call.path === '/api/tips/status') {
        if (down) return new Response('x', { status: 502 })
        return { ...LOCAL, generation }
      }
      if (call.path === '/api/tips/generate') {
        generation = RUNNING
        return json({ reused: false, batch: null, generation: RUNNING }, 202)
      }
      return undefined
    })
    renderApp('/dicas')
    fireEvent.click(await screen.findByRole('button', { name: 'Gerar dicas' }))
    await screen.findByText('Gerando as dicas…')
    down = true
    await act(() => vi.advanceTimersByTimeAsync(3100))
    await act(() => vi.advanceTimersByTimeAsync(6100))
    await screen.findByText(/Sem conexão/i)
    // O back volta, sem memória da execução.
    down = false
    generation = IDLE
    await act(() => vi.advanceTimersByTimeAsync(12100))
    const notice = (await screen.findByText('A geração foi interrompida')).closest('.notice') as HTMLElement
    expect(notice).toHaveTextContent('O servidor reiniciou durante a geração')
    expect(screen.queryByText('Gerando as dicas…')).not.toBeInTheDocument()
    fireEvent.click(within(notice).getByRole('button', { name: 'Gerar de novo' }))
    await waitFor(() => expect(posts(calls)).toHaveLength(2))
  })

  it('B7: sem ter visto a geração rodando, um status neutro não vira "interrompida"', async () => {
    stubApi({}, (call) =>
      call.path === '/api/tips/generate' ? json({ reused: false, batch: null, generation: RUNNING }, 202) : undefined,
    )
    renderApp('/dicas')
    fireEvent.click(await screen.findByRole('button', { name: 'Gerar dicas' }))
    await waitFor(() => expect(screen.queryByText('A geração foi interrompida')).not.toBeInTheDocument())
  })

  it('D1: um aviso de resultado por vez (a falha antiga some ao reaproveitar; o erro novo esconde o resultado antigo)', async () => {
    const failedBefore: TipsGeneration = { ...IDLE, state: 'failed', error: 'provider_error', message: 'O provedor respondeu 500.', finished_at: 'x', data_may_have_been_sent: true }
    stubApi({ status: { ...LOCAL, generation: failedBefore } }, (call) =>
      call.path === '/api/tips/generate' ? { reused: true, batch: 3, generation: IDLE } : undefined,
    )
    renderApp('/dicas')
    expect(await screen.findByText('O provedor devolveu um erro')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Tentar de novo' }))
    await screen.findByText('Nada mudou desde a última geração')
    expect(screen.queryByText('O provedor devolveu um erro')).not.toBeInTheDocument()
  })

  it('D1: erro de envio (409) não fica ao lado da falha antiga', async () => {
    const failedBefore: TipsGeneration = { ...IDLE, state: 'failed', error: 'provider_error', message: 'O provedor respondeu 500.', finished_at: 'x', data_may_have_been_sent: true }
    stubApi({ status: { ...LOCAL, generation: failedBefore } }, (call) =>
      call.path === '/api/tips/generate' ? apiError('summary_empty', 'Não há partidas analisadas.') : undefined,
    )
    renderApp('/dicas')
    fireEvent.click(await screen.findByRole('button', { name: 'Tentar de novo' }))
    await screen.findByText('Ainda não há partidas analisadas')
    expect(screen.queryByText('O provedor devolveu um erro')).not.toBeInTheDocument()
  })

  it('D1: abrir a confirmação esconde o aviso antigo', async () => {
    const failedBefore: TipsGeneration = { ...IDLE, state: 'failed', error: 'provider_error', message: 'O provedor respondeu 500.', finished_at: 'x', data_may_have_been_sent: true }
    stubApi({ status: { ...EXTERNAL, generation: failedBefore } })
    renderApp('/dicas')
    fireEvent.click(await screen.findByRole('button', { name: 'Tentar de novo' }))
    await screen.findByRole('region', { name: 'Confirmar o envio' })
    expect(screen.queryByText('O provedor devolveu um erro')).not.toBeInTheDocument()
  })

  const noValid = (reasons: unknown): TipsStatus => ({
    ...LOCAL,
    generation: {
      ...IDLE, state: 'failed', error: 'no_valid_tips', message: 'Nenhuma dica passou.', finished_at: 'x', data_may_have_been_sent: true,
      result: { outcome: 'saved', batch: null, tips: 0, discarded: [], retried: false, ...(reasons === undefined ? {} : { discard_reasons: reasons }) } as never,
    },
  })

  it('D2: no_valid_tips explica o motivo dominante, em vez de sempre dizer "fora do resumo"', async () => {
    stubApi({ status: noValid({ number_not_in_summary: 4, malformed: 1 }) })
    renderApp('/dicas')
    await screen.findByText('Nenhuma dica do modelo passou na verificação')
    expect(screen.getByText(/4 de 5 continham números que não estão no resumo/)).toBeInTheDocument()
    expect(screen.queryByText(/citavam números, lances ou fontes/)).not.toBeInTheDocument()
  })

  it('D2: motivos variados são listados; sem o campo, o texto é genérico', async () => {
    stubApi({ status: noValid({ malformed: 2, unknown_action: 2 }) })
    let view = renderApp('/dicas')
    expect(await screen.findByText(/por motivos variados: 2 vieram em formato inválido.*2 sugeriam ações/)).toBeInTheDocument()
    view.unmount()
    stubApi({ status: noValid(undefined) })
    view = renderApp('/dicas')
    expect(await screen.findByText(/nenhuma dica passou na verificação \(citar só números/)).toBeInTheDocument()
    view.unmount()
    stubApi({ status: noValid({}) })
    renderApp('/dicas')
    expect(await screen.findByText(/nenhuma dica passou na verificação \(citar só números/)).toBeInTheDocument()
  })

  it('D3: a confirmação diz que pode reaproveitar sem enviar; com "lote novo" garante o envio', async () => {
    stubApi({ status: EXTERNAL })
    let view = renderApp('/dicas')
    fireEvent.click(await screen.findByRole('button', { name: 'Gerar dicas' }))
    let dialog = await screen.findByRole('region', { name: 'Confirmar o envio' })
    expect(dialog).toHaveTextContent('reaproveita esse lote e não envia nada')
    expect(dialog).not.toHaveTextContent('Isto vai enviar')
    view.unmount()

    stubApi({ status: { ...EXTERNAL, generation: { ...IDLE, state: 'failed', error: 'provider_error', message: 'x', finished_at: 'x', data_may_have_been_sent: true } } }, (call) =>
      call.path === '/api/tips/generate' ? { reused: true, batch: 3, generation: IDLE } : undefined,
    )
    view = renderApp('/dicas')
    fireEvent.click(await screen.findByRole('button', { name: 'Tentar de novo' }))
    dialog = await screen.findByRole('region', { name: 'Confirmar o envio' })
    expect(dialog).toHaveTextContent('reaproveita esse lote')
  })

  it('D3: "gerar lote novo mesmo assim" (force) diz que vai enviar, sem a promessa de reaproveitar', async () => {
    let n = 0
    stubApi({ status: EXTERNAL }, (call) => {
      if (call.path === '/api/tips/generate') {
        n += 1
        return n === 1 ? { reused: true, batch: 3, generation: IDLE } : undefined
      }
      return undefined
    })
    renderApp('/dicas')
    fireEvent.click(await screen.findByRole('button', { name: 'Gerar dicas' }))
    const first = await screen.findByRole('region', { name: 'Confirmar o envio' })
    await within(first).findByText(/cerca de 3\.120 tokens/)
    fireEvent.click(within(first).getByRole('button', { name: 'Enviar e gerar dicas' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Gerar um lote novo mesmo assim' }))
    const dialog = await screen.findByRole('region', { name: 'Confirmar o envio' })
    expect(dialog).toHaveTextContent('Isto vai enviar')
    expect(dialog).not.toHaveTextContent('reaproveita')
  })

  it('D4: "Foi útil" e "Dispensar" levam o título da dica no nome acessível', async () => {
    stubApi()
    renderApp('/dicas')
    await screen.findByText(TIP.title)
    expect(screen.getByRole('button', { name: `Foi útil: ${TIP.title}` })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: `Dispensar: ${TIP2.title}` })).toBeInTheDocument()
    // Os nomes são únicos: dá para distinguir as dicas só pelo botão.
    const names = screen.getAllByRole('button', { name: /^Foi útil: / }).map((b) => b.getAttribute('aria-label'))
    expect(new Set(names).size).toBe(names.length)
  })

  it('D5: o cartão de gerar avisa que temas, trilhas e puzzles ignoram o filtro de ritmo', async () => {
    stubApi()
    renderApp('/dicas')
    const card = await screen.findByRole('region', { name: 'Gerar dicas' })
    expect(card).toHaveTextContent('Temas, trilhas e puzzles ignoram o filtro')
  })

  it('B6: um erro no fluxo local (sem confirmação) leva o foco à mensagem', async () => {
    stubApi({}, (call) =>
      call.path === '/api/tips/generate' ? apiError('summary_empty', 'Não há partidas analisadas.') : undefined,
    )
    renderApp('/dicas')
    fireEvent.click(await screen.findByRole('button', { name: 'Gerar dicas' }))
    const notice = (await screen.findByText('Ainda não há partidas analisadas')).closest('.notice') as HTMLElement
    await waitFor(() => expect(notice).toHaveFocus())
  })

  it('B7: se o servidor volta com o resultado de OUTRA geração, não diz "interrompida"', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    let generation: TipsGeneration = IDLE
    stubApi({}, (call) => {
      if (call.path === '/api/tips/status') return { ...LOCAL, generation }
      if (call.path === '/api/tips/generate') {
        generation = RUNNING
        return json({ reused: false, batch: null, generation: RUNNING }, 202)
      }
      return undefined
    })
    renderApp('/dicas')
    fireEvent.click(await screen.findByRole('button', { name: 'Gerar dicas' }))
    await screen.findByText('Gerando as dicas…')
    generation = { ...SAVED(9), started_at: '2026-12-09T15:00:00Z' }
    await act(() => vi.advanceTimersByTimeAsync(3100))
    await screen.findByText(/Última geração neste servidor/)
    expect(screen.queryByText('A geração foi interrompida')).not.toBeInTheDocument()
  })

  it('D6: "só" não vem maiúsculo no meio da frase da auditoria', async () => {
    stubApi({ status: EXTERNAL })
    renderApp('/dicas?view=audit')
    await screen.findByText('O que nunca sai')
    expect(screen.getByText(/Datas: só o dia/)).toBeInTheDocument()
    expect(screen.queryByText(/Datas: Só/)).not.toBeInTheDocument()
  })
})

describe('Dicas: versão compacta', () => {
  it('o estado do modelo é uma linha com selos e os detalhes ficam recolhidos', async () => {
    stubApi({ status: EXTERNAL })
    renderApp('/dicas')
    const card = await screen.findByRole('region', { name: 'Modelo de linguagem' })
    const line = card.querySelector('.model-line')!
    expect(line).toHaveTextContent('Ligado')
    expect(line).toHaveTextContent('Fora desta máquina')
    expect(line).toHaveTextContent('Anthropic · claude-sonnet-5-5')
    const details = card.querySelector('details')!
    expect(details.open).toBe(false)
    expect(within(card).getByText('Detalhes')).toBeInTheDocument()
    fireEvent.click(within(card).getByText('Detalhes'))
  })

  it('destino local mostra o selo Local; desligado mostra o problema na linha e o exemplo nos detalhes', async () => {
    stubApi({ status: LOCAL })
    const view = renderApp('/dicas')
    expect((await screen.findByRole('region', { name: 'Modelo de linguagem' })).querySelector('.model-line')).toHaveTextContent('Local')
    view.unmount()
    stubApi({ status: OFF, list: { batch: null, tips: [], generation: IDLE } })
    renderApp('/dicas')
    const card = await screen.findByRole('region', { name: 'Modelo de linguagem' })
    expect(card.querySelector('.model-line')).toHaveTextContent(/Defina LLM_PROVIDER no .env/)
    expect(card.querySelector('.model-line')).not.toHaveTextContent('Local')
    expect(card.querySelector('.model-line')).not.toHaveTextContent('Fora desta máquina')
    expect(card.querySelector('details')!.contains(screen.getByLabelText('Exemplos de configuração do .env'))).toBe(true)
  })

  it('cada dica mostra título, selo, uma frase e uma evidência; o resto fica em "Ver os números"', async () => {
    const long: Tip = { ...TIP, explanation: 'Em 56% dos seus erros o lance foi no meio-jogo. Revise antes de mover cada peça.' }
    stubApi({ list: { ...LIST, tips: [long] } })
    renderApp('/dicas')
    const list = await screen.findByRole('list', { name: 'Dicas do lote 3' })
    const item = list.querySelector<HTMLElement>(':scope > li')!
    const visible = item.querySelector('details')!
    expect(visible.open).toBe(false)
    expect(within(item).getByText('Em 56% dos seus erros o lance foi no meio-jogo.')).toBeInTheDocument()
    const evidence = item.querySelector('.tip-evidence')!
    expect(evidence).toHaveTextContent('56,06%')
    expect(evidence).toHaveTextContent('Parte dos seus erros')
    expect(evidence).not.toHaveTextContent('185')
    expect(within(visible).getByText('Revise antes de mover cada peça.')).toBeInTheDocument()
    expect(within(item).getByText('Ver os números')).toBeInTheDocument()
    expect(within(visible).getByText('Números em que esta dica se apoia')).toBeInTheDocument()
    expect(item.querySelector(':scope > p')!.textContent).not.toContain('Revise')
  })

  it('dica sem números e de uma frase não tem "Ver os números"', async () => {
    stubApi({ list: { ...LIST, tips: [{ ...TIP, sources: [], explanation: 'Só uma frase.' }] } })
    renderApp('/dicas')
    const list = await screen.findByRole('list', { name: 'Dicas do lote 3' })
    expect(within(list).queryByText('Ver os números')).toBeNull()
    expect(list.querySelector('.tip-evidence')).toBeNull()
  })

  it('"Foi útil" e "Dispensar" têm ícone e continuam com o nome completo', async () => {
    stubApi()
    renderApp('/dicas')
    const list = await screen.findByRole('list', { name: 'Dicas do lote 3' })
    for (const name of [`Foi útil: ${TIP.title}`, `Dispensar: ${TIP.title}`]) {
      const button = within(list).getByRole('button', { name })
      expect(button.querySelector('svg[aria-hidden="true"]')).not.toBeNull()
    }
  })
})

describe('Dicas: estilo compacto', () => {
  it('os botões com ícone alinham ícone e texto', () => {
    const css = readFileSync(`${process.cwd()}/src/styles/tips.css`, 'utf8')
    expect(css).toMatch(/\.tip-actions \.button\s*\{[^}]*display:\s*inline-flex[^}]*align-items:\s*center/)
  })
})

describe('Dicas: número em destaque por tipo de estatística', () => {
  const main = (key: string, stat: Record<string, unknown>) => describeStat(key, stat).facts.find((fact) => fact.highlight)

  it('fase: a perda média por lance, não o volume de lances', () => {
    const fact = main('phase.middlegame', { user_moves: 7760, errors: 310, share_of_errors: 0.41, avg_loss_per_move: 6.6 })
    expect(fact).toEqual({ label: 'Perda média por lance (pontos)', value: '6,6', highlight: true })
  })

  it('trilha: a perda média por erro; abertura: o aproveitamento; puzzles: a taxa de acerto', () => {
    expect(main('trail.middlegame.hanging', { puzzles: 18, avg_loss_per_error: 39.6 })?.label).toBe('Perda média por erro (pontos)')
    expect(main('opening.white.queens-gambit-accepted', { games: 40, score: 0.4125 })).toMatchObject({ label: 'Aproveitamento', value: '41,25%' })
    expect(main('puzzles', { attempts: 12, correct: 6, accuracy: 0.5 })).toMatchObject({ label: 'Taxa de acerto', value: '50%' })
    expect(main('kp.1', { move_number: 14, loss: 16.7 })).toMatchObject({ label: 'Perda (pontos)' })
  })

  it('perdas médias e perda mostram sempre uma casa decimal', () => {
    expect(main('phase.middlegame', { avg_loss_per_move: 6 })).toMatchObject({ value: '6,0' })
    expect(main('trail.middlegame.hanging', { avg_loss_per_error: 40 })).toMatchObject({ value: '40,0' })
    expect(main('kp.1', { move_number: 14, loss: 17 })).toMatchObject({ value: '17,0' })
  })

  it('taxa de acerto com menos de 10 tentativas não é destaque: o destaque é o número de tentativas', () => {
    expect(main('puzzles', { attempts: 2, correct: 0, accuracy: 0 })).toMatchObject({ label: 'Tentativas', value: '2' })
    expect(main('puzzles', { attempts: 9, correct: 4, accuracy: 0.44 })?.label).toBe('Tentativas')
    expect(main('puzzles', { attempts: 10, correct: 5, accuracy: 0.5 })?.label).toBe('Taxa de acerto')
    expect(main('x', { attempts: 2, accuracy: 0, score: 0.5 })?.label).toBe('Aproveitamento')
    expect(describeStat('puzzles', { attempts: 2, accuracy: 0 }).facts.filter((fact) => fact.highlight)).toHaveLength(1)
  })

  it('com vários números de peso, a ordem de preferência decide', () => {
    expect(main('x', { avg_loss_per_error: 30, avg_loss_per_move: 6, share_of_errors: 0.4, score: 0.5 })?.label).toBe('Perda média por erro (pontos)')
    expect(main('x', { avg_loss_per_move: 6, share_of_errors: 0.4, score: 0.5 })?.label).toBe('Perda média por lance (pontos)')
    expect(main('x', { share_of_errors: 0.4, score: 0.5 })?.label).toBe('Parte dos seus erros')
    expect(main('x', { score: 0.5, accuracy: 0.9 })?.label).toBe('Aproveitamento')
  })

  it('só um fato é destaque; sem nenhum fato de peso, nada é destacado', () => {
    const facts = describeStat('phase.middlegame', { user_moves: 7760, avg_loss_per_move: 6.6, share_of_errors: 0.41 }).facts
    expect(facts.filter((fact) => fact.highlight)).toHaveLength(1)
    expect(main('overall', { games: 40, user_moves: 100 })).toBeUndefined()
  })

  it('a dica mostra o destaque do primeiro item de apoio que tem um, nunca o volume', async () => {
    const tip: Tip = { ...TIP, sources: [
      { key: 'period.recent', stat: { id: 'period.recent', games: 41 } },
      { key: 'phase.middlegame', stat: { id: 'phase.middlegame', user_moves: 7760, avg_loss_per_move: 6.6 } },
    ] }
    stubApi({ list: { ...LIST, tips: [tip] } })
    renderApp('/dicas')
    const list = await screen.findByRole('list', { name: 'Dicas do lote 3' })
    const evidence = list.querySelector('.tip-evidence')!
    expect(evidence).toHaveTextContent('6,6')
    expect(evidence).not.toHaveTextContent('7.760')
  })

  it('sem destaque a dica não mostra evidência', async () => {
    stubApi({ list: { ...LIST, tips: [{ ...TIP, sources: [{ key: 'period.recent', stat: { id: 'period.recent', games: 41 } }] }] } })
    renderApp('/dicas')
    const list = await screen.findByRole('list', { name: 'Dicas do lote 3' })
    expect(list.querySelector('.tip-evidence')).toBeNull()
  })
})
