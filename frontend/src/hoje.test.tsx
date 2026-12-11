import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { Tip, TrainingStats } from './api/types'
import { firstSentence, minutesText, planItems, streakDots, topTip } from './today'
import { AnalysisPanel } from './components/AnalysisPanel'
import { gameItem, IDLE_ANALYSIS, renderApp } from './test/revisao'

const json = (data: unknown, status = 200) =>
  new Response(JSON.stringify(data), { status, headers: { 'Content-Type': 'application/json' } })

const tip = (overrides: Partial<Tip> = {}): Tip => ({
  id: 1,
  position: 1,
  title: 'Cuidado com peças soltas',
  explanation: 'Em 56% dos seus erros a peça estava solta. Revise antes de mover.',
  priority: 'medium',
  feedback: null,
  sources: [],
  action: null,
  ...overrides,
})

const COUNTS = { due: 3, new_available: 4, new_today: 0, new_per_day: 5 }
const GENERATION = { state: 'idle', total: 10, pending: 0, error: null, skipped: 0 }
const day = (date: string, reviewed: number) => ({ date, reviewed, correct: reviewed })
const STATS = (overrides: Partial<TrainingStats> = {}): TrainingStats => ({
  generation: GENERATION,
  reviewed: 0,
  correct: 0,
  accuracy: null,
  streak_days: 0,
  by_day: [],
  ...overrides,
} as TrainingStats)

interface Routes {
  tips?: unknown
  queue?: unknown
  stats?: unknown
  games?: unknown
  analysis?: unknown
}

function stub(routes: Routes, seen: string[] = []) {
  const tipsOut = routes.tips ?? { batch: null, tips: [], generation: {} }
  const answers: Record<string, unknown> = {
    '/api/tips': tipsOut,
    '/api/training/queue': routes.queue ?? { generation: GENERATION, today: '2026-12-09', counts: { due: 0, new_available: 0, new_today: 0, new_per_day: 5 }, items: [] },
    '/api/training/stats': routes.stats ?? STATS(),
    '/api/games': routes.games ?? { total: 0, limit: 1, offset: 0, games: [] },
    '/api/analysis': routes.analysis ?? IDLE_ANALYSIS,
  }
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = new URL(String(input), 'http://localhost')
      seen.push(`${init?.method ?? 'GET'} ${url.pathname}${url.search}`)
      if (url.pathname === '/api/health') return json({ status: 'ok', username: 'alice' })
      if (url.pathname === '/api/sync') return json({ state: 'idle', started_at: null, finished_at: null, progress: null, error: null, last_success_at: null })
      if (url.pathname in answers) {
        const answer = answers[url.pathname]
        return answer instanceof Response ? answer : json(answer)
      }
      return json({ error: { code: 'internal_error', message: 'sem simulação' } }, 500)
    }),
  )
}

afterEach(() => vi.unstubAllGlobals())

const card = (name: string) => screen.getByRole('region', { name })

describe('today.ts', () => {
  it('a dica do topo é a de maior prioridade que não foi dispensada, depois a de menor posição', () => {
    const tips = [
      tip({ id: 1, position: 1, priority: 'low' }),
      tip({ id: 2, position: 3, priority: 'high' }),
      tip({ id: 3, position: 2, priority: 'high' }),
      tip({ id: 4, position: 1, priority: 'high', feedback: 'dismissed' }),
    ]
    expect(topTip(tips)?.id).toBe(3)
    expect(topTip([tip({ feedback: 'dismissed' })])).toBeNull()
    expect(topTip([])).toBeNull()
    expect(topTip([tip({ id: 9, feedback: 'useful' })])?.id).toBe(9)
  })

  it('a primeira frase termina no primeiro ponto final seguido de espaço', () => {
    expect(firstSentence('Em 56% dos erros. Segunda frase.')).toBe('Em 56% dos erros.')
    expect(firstSentence('Vale 1.5 ponto. Outra')).toBe('Vale 1.5 ponto.')
    expect(firstSentence('Sem ponto final')).toBe('Sem ponto final')
    expect(firstSentence('Pergunta? Resposta.')).toBe('Pergunta?')
    expect(firstSentence('  vários   espaços. fim ')).toBe('vários espaços.')
  })

  it('o plano tem no máximo 3 itens (um por tipo), com minutos estimados', () => {
    const items = planItems(COUNTS, 7)
    expect(items).toHaveLength(3)
    expect(items.map((item) => [item.key, item.text, item.minutes, item.to])).toEqual([
      ['due', 'Rever 3 puzzles', 3, '/treino'],
      ['new', 'Resolver 4 puzzles novos', 8, '/treino'],
      ['last-game', 'Revisar a última partida', 5, '/partidas/7'],
    ])
    expect(planItems({ ...COUNTS, due: 1, new_available: 1 }, null).map((item) => item.text)).toEqual([
      'Rever 1 puzzle',
      'Resolver 1 puzzle novo',
    ])
    expect(planItems({ ...COUNTS, due: 0, new_available: 0 }, null)).toEqual([])
    expect(planItems(null, 4).map((item) => item.key)).toEqual(['last-game'])
    expect(minutesText(8)).toBe('cerca de 8 min')
  })

  it('a sequência mostra só os 7 últimos dias', () => {
    const days = Array.from({ length: 10 }, (_, i) => day(`2026-12-${String(i + 1).padStart(2, '0')}`, i % 2))
    const dots = streakDots(days)
    expect(dots).toHaveLength(7)
    expect(dots[0].date).toBe('2026-12-04')
    expect(dots.map((dot) => dot.trained)).toEqual([true, false, true, false, true, false, true])
  })
})

describe('Painel: dica, plano e sequência', () => {
  it('mostra a dica de maior prioridade com uma frase e o link para Dicas, sem gerar nada', async () => {
    const seen: string[] = []
    stub({ tips: { batch: { id: 1 }, tips: [tip({ priority: 'low', title: 'Baixa' }), tip({ id: 2, position: 2, priority: 'high', title: 'Alta importância' })], generation: {} } }, seen)
    renderApp('/')
    const dica = await screen.findByRole('region', { name: 'Dica do treinador' })
    expect(await within(dica).findByText('Alta importância')).toBeInTheDocument()
    expect(within(dica).getByText('Prioridade alta')).toBeInTheDocument()
    expect(within(dica).getByText('Em 56% dos seus erros a peça estava solta.')).toBeInTheDocument()
    expect(within(dica).queryByText(/Revise antes de mover/)).toBeNull()
    expect(within(dica).getByRole('link', { name: 'Ver as dicas do treinador' })).toHaveAttribute('href', '/dicas')
    expect(seen.some((call) => call.startsWith('POST') && call.includes('tips'))).toBe(false)
    expect(seen).toContain('GET /api/tips')
  })

  it('sem dicas ou com todas dispensadas diz isso com texto neutro', async () => {
    stub({})
    renderApp('/')
    expect(await within(await screen.findByRole('region', { name: 'Dica do treinador' })).findByText('Ainda não há dicas geradas.')).toBeInTheDocument()
  })

  it('todas dispensadas: avisa sem mostrar a dica', async () => {
    stub({ tips: { batch: { id: 1 }, tips: [tip({ feedback: 'dismissed' })], generation: {} } })
    renderApp('/')
    const dica = await screen.findByRole('region', { name: 'Dica do treinador' })
    expect(await within(dica).findByText('Você dispensou todas as dicas deste lote.')).toBeInTheDocument()
    expect(within(dica).queryByText('Cuidado com peças soltas')).toBeNull()
  })

  it('erro nas dicas: mensagem e tentar de novo próprios, mantendo o link', async () => {
    stub({ tips: json({ error: { code: 'internal_error', message: 'falhou' } }, 500) })
    renderApp('/')
    const dica = await screen.findByRole('region', { name: 'Dica do treinador' })
    expect(await within(dica).findByText('Não foi possível carregar a dica.')).toBeInTheDocument()
    expect(within(dica).getByRole('button', { name: 'Tentar de novo: a dica' })).toBeInTheDocument()
    expect(within(dica).getByRole('link', { name: 'Ver as dicas do treinador' })).toBeInTheDocument()
  })

  it('o plano lista os itens com minutos estimados e a última partida analisada', async () => {
    const seen: string[] = []
    stub({ queue: { generation: GENERATION, today: '2026-12-09', counts: COUNTS, items: [] }, games: { total: 1, limit: 1, offset: 0, games: [gameItem({ id: 42 })] } }, seen)
    renderApp('/')
    const plano = await screen.findByRole('region', { name: 'Plano de hoje' })
    expect(await within(plano).findByRole('link', { name: 'Rever 3 puzzles' })).toHaveAttribute('href', '/treino')
    expect(within(plano).getByRole('link', { name: 'Resolver 4 puzzles novos' })).toBeInTheDocument()
    expect(within(plano).getByRole('link', { name: 'Revisar a última partida' })).toHaveAttribute('href', '/partidas/42')
    expect(within(plano).getAllByText(/^cerca de \d+ min$/).map((el) => el.textContent)).toEqual(['cerca de 3 min', 'cerca de 8 min', 'cerca de 5 min'])
    expect(within(plano).getByText('Total: cerca de 16 min. Os minutos são uma estimativa.')).toBeInTheDocument()
    expect(seen).toContain('GET /api/games?analyzed=true&limit=1')
  })

  it('erro só na fila: avisa dos puzzles com tentar de novo, mantém a revisão da última partida e não soma o total', async () => {
    const seen: string[] = []
    stub({ queue: json({ error: { code: 'internal_error', message: 'x' } }, 500), games: { total: 1, limit: 1, offset: 0, games: [gameItem({ id: 42 })] } }, seen)
    renderApp('/')
    const plano = await screen.findByRole('region', { name: 'Plano de hoje' })
    expect(await within(plano).findByText('Não foi possível carregar os puzzles de hoje.')).toBeInTheDocument()
    expect(within(plano).getByRole('link', { name: 'Revisar a última partida' })).toHaveAttribute('href', '/partidas/42')
    expect(within(plano).queryByText(/^Total:/)).toBeNull()
    expect(within(plano).queryByText('Nada pendente para hoje.')).toBeNull()
    const before = seen.filter((call) => call.includes('/api/training/queue')).length
    fireEvent.click(within(plano).getByRole('button', { name: 'Tentar de novo: os puzzles de hoje' }))
    await waitFor(() => expect(seen.filter((call) => call.includes('/api/training/queue')).length).toBe(before + 1))
  })

  it('erro na fila sem nenhuma partida analisada: só o aviso, sem lista nem total', async () => {
    stub({ queue: json({ error: { code: 'internal_error', message: 'x' } }, 500), games: { total: 0, limit: 1, offset: 0, games: [] } })
    renderApp('/')
    const plano = await screen.findByRole('region', { name: 'Plano de hoje' })
    expect(await within(plano).findByText('Não foi possível carregar os puzzles de hoje.')).toBeInTheDocument()
    expect(within(plano).queryByRole('list')).toBeNull()
    expect(within(plano).queryByText(/^Total:/)).toBeNull()
  })

  it('sem nada pendente o plano diz isso', async () => {
    stub({})
    renderApp('/')
    const plano = await screen.findByRole('region', { name: 'Plano de hoje' })
    expect(await within(plano).findByText('Nada pendente para hoje.')).toBeInTheDocument()
  })

  it('a sequência mostra os dias seguidos e 7 pontos com nome acessível', async () => {
    const by_day = ['04', '05', '06', '07', '08', '09', '10'].map((d, i) => day(`2026-12-${d}`, i >= 4 ? 2 : 0))
    stub({ stats: STATS({ streak_days: 3, by_day }) })
    renderApp('/')
    const seq = await screen.findByRole('region', { name: 'Sequência' })
    expect(await within(seq).findByText('dias seguidos')).toBeInTheDocument()
    expect(within(seq).getByText('3')).toBeInTheDocument()
    const list = within(seq).getByRole('list', { name: 'Últimos 7 dias de treino' })
    const dots = within(list).getAllByRole('listitem')
    expect(dots.map((dot) => dot.getAttribute('aria-label'))).toEqual([
      '04/12/2026: sem treino', '05/12/2026: sem treino', '06/12/2026: sem treino', '07/12/2026: sem treino',
      '08/12/2026: treinou', '09/12/2026: treinou', '10/12/2026: treinou',
    ])
    expect(dots.filter((dot) => dot.className.includes('streak-dot-on'))).toHaveLength(3)
    expect(within(seq).queryByText(/Resolva um puzzle hoje/)).toBeNull()
  })

  it('sequência zerada incentiva sem culpa e 1 dia fica no singular', async () => {
    stub({ stats: STATS({ streak_days: 0 }) })
    renderApp('/')
    expect(await screen.findByText('Resolva um puzzle hoje para começar uma sequência.')).toBeInTheDocument()
  })

  it('1 dia seguido usa o singular', async () => {
    stub({ stats: STATS({ streak_days: 1 }) })
    renderApp('/')
    const seq = await screen.findByRole('region', { name: 'Sequência' })
    expect(await within(seq).findByText('dia seguido')).toBeInTheDocument()
  })

  it('erro de uma parte não derruba as outras', async () => {
    stub({ stats: json({ error: { code: 'internal_error', message: 'x' } }, 500), tips: { batch: { id: 1 }, tips: [tip()], generation: {} } })
    renderApp('/')
    expect(await within(await screen.findByRole('region', { name: 'Sequência' })).findByText('Não foi possível carregar a sequência.')).toBeInTheDocument()
    expect(await within(card('Dica do treinador')).findByText('Cuidado com peças soltas')).toBeInTheDocument()
    fireEvent.click(within(card('Sequência')).getByRole('button', { name: 'Tentar de novo: a sequência' }))
  })
})

describe('Painel: análise das partidas', () => {
  it('sem partidas pendentes vira uma linha de estado, sem formulário', async () => {
    stub({})
    renderApp('/')
    const text = await screen.findByText(/Nenhuma partida pendente de análise\. Stockfish 16, profundidade\s+12\./)
    expect(screen.getByRole('region', { name: 'Análise das partidas' })).toContainElement(text)
    expect(screen.queryByRole('button', { name: 'Analisar partidas' })).toBeNull()
    expect(screen.queryByRole('heading', { name: 'Análise das partidas' })).toBeNull()
  })

  it('com partidas pendentes continua o cartão com o formulário', async () => {
    stub({ analysis: { ...IDLE_ANALYSIS, pending_games: 12 } })
    renderApp('/')
    expect(await screen.findByRole('button', { name: 'Analisar partidas' })).toBeEnabled()
    expect(screen.getByRole('heading', { name: 'Análise das partidas' })).toBeInTheDocument()
  })

  it('sem partidas pendentes mas com erro de leitura continua o cartão com o erro', () => {
    render(
      <AnalysisPanel
        status={IDLE_ANALYSIS}
        requestError="Sem conexão"
        starting={false}
        onStart={() => {}}
        onStop={() => {}}
        onReload={() => {}}
      />,
    )
    expect(screen.getByRole('heading', { name: 'Análise das partidas' })).toBeInTheDocument()
    expect(screen.getByText('Sem conexão')).toBeInTheDocument()
  })

  it('sem o Stockfish continua o cartão com o aviso', async () => {
    stub({ analysis: { ...IDLE_ANALYSIS, engine: { available: false, version: null, depth: 0 } } })
    renderApp('/')
    expect(await screen.findByText('Stockfish não encontrado')).toBeInTheDocument()
  })
})
