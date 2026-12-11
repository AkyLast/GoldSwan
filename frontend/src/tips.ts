// Dicas (etapa 6): URL, rótulos e leitura das estatísticas de origem (docs/API.md, "Etapa 6").
import type {
  Color,
  DiscardReason,
  LlmProblem,
  LlmProvider,
  Tip,
  TipAction,
  TipPriority,
  TipsErrorCode,
  TimeClass,
} from './api/types'
import { formatNumber } from './format'
import { openingsLink } from './openingParams'
import { trainingLink } from './training'
import { PHASE_LABEL, THEME_LABEL } from './training'

export type TipsView = 'tips' | 'audit' | 'history'
export type TipsShow = 'active' | 'useful' | 'dismissed' | 'all'

export const SHOW_OPTIONS: { value: TipsShow; label: string }[] = [
  { value: 'active', label: 'Ativas' },
  { value: 'useful', label: 'Úteis' },
  { value: 'dismissed', label: 'Dispensadas' },
  { value: 'all', label: 'Todas' },
]

export const TIME_CLASS_OPTIONS: { value: TimeClass; label: string }[] = [
  { value: 'bullet', label: 'Bullet' },
  { value: 'blitz', label: 'Blitz' },
  { value: 'rapid', label: 'Rápida' },
  { value: 'daily', label: 'Diária' },
]
export const timeClassLabel = (value: TimeClass | null) =>
  TIME_CLASS_OPTIONS.find((option) => option.value === value)?.label ?? 'Todas as partidas'

export interface TipsParams {
  view: TipsView
  batch: number | null
  timeClass: TimeClass | null
  show: TipsShow
}

export const isBatchId = (value: string | null): value is string =>
  value !== null && /^[1-9]\d{0,14}$/.test(value)

export function readTipsParams(params: URLSearchParams): TipsParams {
  const view = params.get('view')
  const batch = params.get('batch')
  const timeClass = params.get('time_class')
  const show = params.get('show')
  return {
    view: view === 'audit' || view === 'history' ? view : 'tips',
    batch: isBatchId(batch) ? Number(batch) : null,
    timeClass: TIME_CLASS_OPTIONS.some((option) => option.value === timeClass) ? (timeClass as TimeClass) : null,
    show: show === 'useful' || show === 'dismissed' || show === 'all' ? show : 'active',
  }
}

/** Só o que difere do padrão entra na URL. */
export function tipsLink(target: Partial<TipsParams>): string {
  const query = new URLSearchParams()
  if (target.view && target.view !== 'tips') query.set('view', target.view)
  if (target.batch) query.set('batch', String(target.batch))
  if (target.timeClass) query.set('time_class', target.timeClass)
  if (target.show && target.show !== 'active') query.set('show', target.show)
  const text = query.toString()
  return text ? `/dicas?${text}` : '/dicas'
}

export const PROVIDER_LABEL: Record<LlmProvider, string> = {
  none: 'Nenhum (desligado)',
  openai_compat: 'API compatível com a da OpenAI',
  anthropic: 'Anthropic',
}

export const PRIORITY_LABEL: Record<TipPriority, string> = {
  high: 'Prioridade alta',
  medium: 'Prioridade média',
  low: 'Prioridade baixa',
}

export const PROBLEM_HINT: Record<LlmProblem, string> = {
  disabled: 'O recurso de dicas está desligado.',
  missing_model: 'Falta definir o modelo (LLM_MODEL).',
  missing_base_url: 'Falta o endereço do servidor do modelo (LLM_BASE_URL).',
  invalid_base_url: 'O endereço do modelo (LLM_BASE_URL) precisa começar com http:// ou https://.',
  missing_api_key: 'Falta a chave do provedor (LLM_API_KEY).',
  insecure_base_url:
    'O endereço do modelo usa http:// (sem criptografia) com uma chave e um servidor fora desta máquina: a chave e o resumo viajariam em texto aberto.',
}

export const ERROR_TITLE: Record<TipsErrorCode, string> = {
  provider_unreachable: 'Não foi possível falar com o provedor',
  provider_timeout: 'O provedor demorou demais para responder',
  provider_auth: 'O provedor recusou a chave',
  provider_error: 'O provedor devolveu um erro',
  provider_truncated: 'A resposta do modelo foi cortada no limite de tokens',
  provider_refused: 'O provedor recusou responder',
  invalid_response: 'A resposta do modelo não veio no formato esperado',
  no_valid_tips: 'Nenhuma dica do modelo passou na verificação',
  internal_error: 'Falha inesperada ao gerar as dicas',
}

export const ERROR_HELP: Record<TipsErrorCode, string> = {
  provider_unreachable:
    'Confira se o servidor do modelo está ligado e se LLM_BASE_URL (com o /v1) está certo.',
  provider_timeout:
    'Modelos locais podem ser lentos. Aumente LLM_TIMEOUT_SECONDS no .env, reinicie o servidor e tente de novo.',
  provider_auth: 'Confira LLM_API_KEY no .env (a chave nunca aparece nesta tela), reinicie o servidor e tente de novo.',
  provider_error:
    'Pode ser limite de uso, modelo inexistente ou indisponibilidade. Confira LLM_MODEL e a conta do provedor.',
  provider_truncated:
    'Aumente LLM_MAX_OUTPUT_TOKENS no .env (modelos que pensam gastam parte desse limite), reinicie o servidor e gere de novo. O texto cortado foi descartado.',
  provider_refused:
    'Repetir com o mesmo modelo tende a dar o mesmo resultado. Tente outro modelo ou outro provedor.',
  invalid_response:
    'O modelo foi chamado duas vezes e não devolveu o JSON pedido. Modelos muito pequenos costumam falhar nisso; tente outro.',
  no_valid_tips:
    'O modelo respondeu, mas nenhuma dica passou na verificação (citar só números, lances e fontes do resumo, no formato pedido). As dicas descartadas não foram salvas.',
  internal_error: 'O detalhe está no registro (log) do servidor.',
}

/** Repetir só adianta quando o problema pode passar sozinho; chave, limite e recusa pedem mudar algo antes. */
export const RETRY_HELPS: Record<TipsErrorCode, boolean> = {
  provider_unreachable: true,
  provider_timeout: true,
  provider_error: true,
  provider_auth: false,
  provider_truncated: false,
  provider_refused: false,
  invalid_response: true,
  no_valid_tips: true,
  internal_error: true,
}

/** O que se sabe sobre o envio. Sem a informação (null), não se afirma nada. */
export function sentText(sent: boolean | null | undefined): string | null {
  if (sent === false) return 'Nada saiu da sua máquina.'
  if (sent === true) return 'O resumo pode ter chegado ao provedor.'
  return null
}

/** O que cada motivo de descarte quer dizer quando é ele que derruba todas as dicas. */
const DOMINANT_REASON_TEXT: Record<DiscardReason, string> = {
  malformed: 'vieram em formato inválido (campos faltando ou de tipo errado)',
  unknown_source: 'citavam fontes que não estão no resumo enviado',
  unknown_action: 'sugeriam ações que o programa não conhece',
  number_not_in_summary: 'continham números que não estão no resumo',
  move_not_in_summary: 'citavam lances que não estão no resumo',
  over_limit: 'passaram do máximo de dicas por geração',
}

/** Conta os motivos, aceitando o objeto {motivo: n} ou uma lista de motivos. */
function countReasons(reasons: unknown): [DiscardReason, number][] {
  const counts = new Map<DiscardReason, number>()
  const add = (reason: unknown, n: number) => {
    if (typeof reason === 'string' && reason in DOMINANT_REASON_TEXT && n > 0) {
      counts.set(reason as DiscardReason, (counts.get(reason as DiscardReason) ?? 0) + n)
    }
  }
  if (Array.isArray(reasons)) reasons.forEach((reason) => add(reason, 1))
  else if (reasons && typeof reasons === 'object') {
    Object.entries(reasons).forEach(([reason, n]) => add(reason, typeof n === 'number' ? n : 0))
  }
  return [...counts.entries()].sort((a, b) => b[1] - a[1])
}

/** Explica por que todas as dicas foram descartadas; sem o campo do servidor, o texto genérico. */
export function noValidTipsHelp(reasons: unknown): string {
  const sorted = countReasons(reasons)
  const total = sorted.reduce((sum, [, n]) => sum + n, 0)
  if (total === 0) return ERROR_HELP.no_valid_tips
  const [top, count] = sorted[0]
  if (count * 2 > total) {
    return `O modelo respondeu, mas as dicas foram descartadas na verificação: ${count} de ${total} ${DOMINANT_REASON_TEXT[top]}.`
  }
  const parts = sorted.map(([reason, n]) => `${n} ${DOMINANT_REASON_TEXT[reason]}`)
  return `O modelo respondeu, mas as dicas foram descartadas na verificação, por motivos variados: ${parts.join('; ')}.`
}

export const STEP_TEXT = {
  waiting_provider: 'Esperando a resposta do modelo…',
  retrying: 'A resposta veio fora do formato; tentando mais uma vez…',
  saving: 'Guardando as dicas…',
} as const

export const DISCARD_TEXT: Record<DiscardReason, string> = {
  malformed: 'formato inválido',
  unknown_source: 'citava um dado que não está no resumo',
  unknown_action: 'ação inválida',
  number_not_in_summary: 'continha um número que não está no resumo',
  move_not_in_summary: 'citava um lance que não está no resumo',
  over_limit: 'passou do máximo de dicas por geração',
}

/** O filtro de ritmo (time_class) não alcança estes três blocos do resumo (contrato). */
export const TIME_CLASS_SCOPE_TEXT =
  'O filtro vale para as partidas, aberturas, fases e posições-chave. Temas, trilhas e puzzles ignoram o filtro e sempre cobrem tudo.'

/** O que o resumo leva de datas (contrato, "Datas: a lista exata do que sai"). */
export const DATES_SENT =
  'só o dia (sem hora) da primeira e da última partida do escopo e as fronteiras de dois períodos de 30 dias, calculadas a partir delas. Nenhuma partida tem data própria no resumo.'

/** O que o resumo nunca leva (contrato, "O que NUNCA vai no resumo"). */
export const NEVER_SENT = [
  'As partidas em PGN (inteiras ou em pedaços) e os dados brutos do Chess.com.',
  'Endereços (URLs) e identificadores do Chess.com.',
  'O seu nome de usuário no Chess.com.',
  'Nomes e ratings dos adversários, e o seu próprio rating.',
  'Data e hora de cada partida (só as datas descritas acima).',
  'Números internos do banco e o caminho do banco no seu computador.',
  'Texto livre de terceiros: os nomes de abertura vêm só da base de teoria do programa.',
  'A chave do provedor.',
]

// ---- Destino das ações -------------------------------------------------------------------------

const isInt = (value: unknown): value is number => Number.isInteger(value) && (value as number) > 0

/** Endereço do app para uma ação; null se o destino vier fora do contrato (a dica fica sem botão). */
export function actionHref(action: TipAction | null): string | null {
  if (!action) return null
  const target = action.target as unknown
  if (typeof target !== 'object' || target === null) return null
  switch (action.type) {
    case 'open_trail': {
      const { phase, theme } = target as { phase?: string | null; theme?: string | null }
      const link = trainingLink({
        view: 'map',
        trail: { phase: (phase ?? null) as never, theme: (theme ?? null) as never },
      })
      // Filtro desconhecido não vira trilha: abre o mapa.
      return link.includes('phase=') || link.includes('theme=') ? link : trainingLink({ view: 'map' })
    }
    case 'open_opening': {
      const { color, line } = target as { color?: Color; line?: { uci?: string }[] }
      if ((color !== 'white' && color !== 'black') || !Array.isArray(line)) return null
      const ucis = line.map((move) => move?.uci)
      if (ucis.some((uci) => typeof uci !== 'string')) return null
      return openingsLink({ color, filters: {}, line: ucis as string[] })
    }
    case 'open_position': {
      const { game_id, ply } = target as { game_id?: unknown; ply?: unknown }
      return isInt(game_id) && isInt(ply) ? `/partidas/${game_id}?ply=${ply}` : null
    }
    default:
      return null
  }
}

// ---- Estatísticas de origem ------------------------------------------------------------------

const COLOR_NAME: Record<string, string> = { white: 'brancas', black: 'pretas' }
const pct = (value: number) => `${formatNumber(value * 100)}%`
const num = (value: number) => formatNumber(value)
const oneDecimal = (value: number) => value.toLocaleString('pt-BR', { minimumFractionDigits: 1, maximumFractionDigits: 1 })

type Format = (value: number) => string
const FACTS: [field: string, label: string, format: Format][] = [
  ['games', 'Partidas', num],
  ['analyzed_games', 'Partidas analisadas', num],
  ['score', 'Aproveitamento', pct],
  ['user_moves', 'Lances seus', num],
  ['errors', 'Erros', num],
  ['errors_per_game', 'Erros por partida', num],
  ['avg_loss_per_move', 'Perda média por lance (pontos)', oneDecimal],
  ['avg_loss_per_error', 'Perda média por erro (pontos)', oneDecimal],
  ['share_of_errors', 'Parte dos seus erros', pct],
  ['share_of_puzzles', 'Parte dos seus puzzles', pct],
  ['puzzles', 'Puzzles', num],
  ['unlocked', 'Liberados', num],
  ['solved', 'Resolvidos', num],
  ['attempts', 'Tentativas', num],
  ['correct', 'Acertos', num],
  ['accuracy', 'Taxa de acerto', pct],
  ['errors_in_scope', 'Erros nas partidas', num],
  ['became_puzzles', 'Viraram puzzle', num],
  ['discarded', 'Descartados', num],
  ['marked_positions', 'Posições marcadas', num],
  ['games_reached', 'Partidas que chegaram lá', num],
  ['deviations', 'Desvios', num],
  ['deviation_rate', 'Taxa de desvio', pct],
  ['move_number', 'Lance nº', num],
  ['loss', 'Perda (pontos)', oneDecimal],
  ['win_chance_before', 'Chance de vitória antes', (v) => `${num(v)}%`],
  ['win_chance_after', 'Chance de vitória depois', (v) => `${num(v)}%`],
]

export interface StatFact {
  label: string
  value: string
  /** O número que sustenta a dica (não um volume como "Lances seus"). */
  highlight?: boolean
}

/** Menos tentativas que isto e a taxa de acerto não é destaque. */
const MIN_SAMPLE = 10

const HIGHLIGHT_ORDER = [
  'avg_loss_per_error',
  'avg_loss_per_move',
  'share_of_errors',
  'score',
  'accuracy',
  'deviation_rate',
  'loss',
  'errors_per_game',
  'share_of_puzzles',
]

export interface StatView {
  title: string
  facts: StatFact[]
}

function colorName(value: unknown): string {
  return typeof value === 'string' ? (COLOR_NAME[value] ?? value) : ''
}

/** Nome legível do item do resumo (pelo id) e os números que ele traz. */
export function describeStat(key: string, stat: Record<string, unknown>): StatView {
  const text = (field: string) => (typeof stat[field] === 'string' ? (stat[field] as string) : '')
  const parts = key.split('.')
  const kind = parts[0]
  let title = key
  if (key === 'overall') title = 'Resumo geral'
  else if (kind === 'phase') title = `Fase: ${PHASE_LABEL[parts[1] as keyof typeof PHASE_LABEL] ?? parts[1]}`
  else if (kind === 'theme') title = `Tema: ${THEME_LABEL[parts[1] as keyof typeof THEME_LABEL] ?? parts[1]}`
  else if (kind === 'color') title = `Jogando de ${colorName(parts[1])}`
  else if (kind === 'trail')
    title = `Trilha: ${THEME_LABEL[parts[2] as keyof typeof THEME_LABEL] ?? parts[2]} · ${PHASE_LABEL[parts[1] as keyof typeof PHASE_LABEL] ?? parts[1]}`
  else if (kind === 'opening')
    title = `Abertura (${colorName(parts[1])}): ${text('family') || parts.slice(2).join(' ')}`
  else if (kind === 'deviation') title = `Desvio do repertório (${colorName(parts[1])})`
  else if (kind === 'repertoire') title = `Repertório das ${colorName(parts[1])}`
  else if (key === 'period.recent') title = 'Últimos 30 dias'
  else if (key === 'period.previous') title = '30 dias anteriores'
  else if (key === 'puzzles') title = 'Seus puzzles'
  else if (kind === 'kp') title = 'Posição-chave'

  const facts: StatFact[] = []
  const present = (field: string) => typeof stat[field] === 'number' && Number.isFinite(stat[field])
  // Uma taxa de acerto com poucas tentativas não sustenta nada: o número que importa é quantas foram.
  const smallSample = present('accuracy') && present('attempts') && (stat.attempts as number) < MIN_SAMPLE
  const main = HIGHLIGHT_ORDER.filter((field) => !(smallSample && field === 'accuracy')).find(present) ?? (smallSample ? 'attempts' : undefined)
  for (const [field, label, format] of FACTS) {
    const value = stat[field]
    if (typeof value === 'number' && Number.isFinite(value))
      facts.push({ label, value: format(value), ...(field === main ? { highlight: true } : {}) })
  }
  const san = (field: string) => {
    const move = stat[field]
    return typeof move === 'object' && move !== null && typeof (move as { san?: unknown }).san === 'string'
      ? (move as { san: string }).san
      : null
  }
  const played = san('played') ?? text('played')
  const best = san('best') ?? text('expected')
  if (played) facts.push({ label: 'Lance jogado', value: played })
  if (best) facts.push({ label: kind === 'kp' ? 'Melhor lance' : 'Lance esperado', value: best })
  const theory = stat.theory
  if (typeof theory === 'object' && theory !== null) {
    const t = theory as Record<string, unknown>
    if (typeof t.left_by_user === 'number') facts.push({ label: 'Saiu da teoria por você', value: num(t.left_by_user) })
    if (typeof t.left_by_opponent === 'number')
      facts.push({ label: 'Saiu da teoria pelo adversário', value: num(t.left_by_opponent) })
  }
  const delta = stat.delta
  if (typeof delta === 'object' && delta !== null) {
    const d = delta as Record<string, unknown>
    const sign = (v: number) => `${v > 0 ? '+' : ''}${num(v)}`
    if (typeof d.score === 'number') facts.push({ label: 'Mudança no aproveitamento', value: `${sign(d.score * 100)} p.p.` })
    if (typeof d.errors_per_game === 'number')
      facts.push({ label: 'Mudança nos erros por partida', value: sign(d.errors_per_game) })
    if (typeof d.avg_loss_per_move === 'number')
      facts.push({ label: 'Mudança na perda por lance', value: sign(d.avg_loss_per_move) })
  }
  return { title, facts }
}

export const tipSourcesText = (tip: Tip) => tip.sources.map((source) => source.key).join(', ')
