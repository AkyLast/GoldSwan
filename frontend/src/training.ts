// Treino na URL, rótulos e datas (docs/API.md, "Etapa 5").
import { Chess } from 'chess.js'
import type { MoveRef, Phase, PuzzleItem, PuzzleState, PuzzleTheme } from './api/types'

export const PHASES: Phase[] = ['opening', 'middlegame', 'endgame']
export const PHASE_LABEL: Record<Phase, string> = {
  opening: 'Abertura',
  middlegame: 'Meio-jogo',
  endgame: 'Final',
}

export const THEMES: PuzzleTheme[] = ['mate', 'fork', 'skewer', 'pin', 'hanging', 'other']
export const THEME_LABEL: Record<PuzzleTheme, string> = {
  mate: 'Mate',
  fork: 'Garfo',
  skewer: 'Raio-X',
  pin: 'Cravada',
  hanging: 'Peça pendurada',
  other: 'Outro',
}
export const THEME_HINT: Record<PuzzleTheme, string> = {
  mate: 'Um mate, ou impedir o mate do adversário.',
  fork: 'Uma peça ataca dois alvos ao mesmo tempo.',
  skewer: 'Uma peça valiosa é obrigada a sair e deixa outra para trás.',
  pin: 'Uma peça fica presa à linha de uma peça mais importante.',
  hanging: 'Uma peça sem proteção: ganhar a do adversário ou salvar a sua.',
  other: 'Nenhum dos tipos anteriores; o motor garante o lance.',
}

export const THEME_ICON = {
  mate: 'theme-mate',
  fork: 'theme-fork',
  skewer: 'theme-skewer',
  pin: 'theme-pin',
  hanging: 'theme-hanging',
  other: 'theme-other',
} as const satisfies Record<PuzzleTheme, string>

export const STATE_LABEL: Record<PuzzleState, string> = {
  new: 'Novo',
  learning: 'Aprendendo',
  reviewing: 'Em revisão',
  mastered: 'Dominado',
}
export const STATES: PuzzleState[] = ['new', 'learning', 'reviewing', 'mastered']

export type TrainingView = 'today' | 'map' | 'stats'
export const DAY_OPTIONS = [7, 30, 90] as const
export const TRAIL_PAGE_SIZE = 20

const isPhase = (value: string | null): value is Phase => PHASES.includes(value as Phase)
const isTheme = (value: string | null): value is PuzzleTheme => THEMES.includes(value as PuzzleTheme)
const isState = (value: string | null): value is PuzzleState => STATES.includes(value as PuzzleState)

/** Inteiro positivo em texto: qualquer outra coisa nem chega à API. */
export const isPuzzleId = (value: string) => /^[1-9]\d{0,14}$/.test(value)

/** Trilha aberta: fase e tema, ou só um dos dois (vem das dicas: `phase.*` e `theme.*`). */
export interface TrailFilter {
  phase: Phase | null
  theme: PuzzleTheme | null
}

export interface TrainingParams {
  view: TrainingView
  /** Texto cru; quem abre valida com `isPuzzleId`. */
  puzzle: string | null
  trail: TrailFilter | null
  state: PuzzleState | null
  page: number
  days: number
}

export function readTrainingParams(params: URLSearchParams): TrainingParams {
  const named = params.get('view')
  const view: TrainingView = named === 'map' || named === 'stats' ? named : 'today'
  const phase = params.get('phase')
  const theme = params.get('theme')
  const state = params.get('state')
  const page = Number(params.get('page'))
  const days = Number(params.get('days'))
  return {
    view,
    puzzle: params.get('puzzle'),
    trail: isPhase(phase) || isTheme(theme) ? { phase: isPhase(phase) ? phase : null, theme: isTheme(theme) ? theme : null } : null,
    state: isState(state) && state !== null ? state : null,
    page: Number.isInteger(page) && page > 1 ? page : 1,
    days: (DAY_OPTIONS as readonly number[]).includes(days) ? days : 30,
  }
}

/** Endereço do treino a partir do estado; só o que difere do padrão entra na URL. */
export function trainingLink(target: Partial<Omit<TrainingParams, 'puzzle'>> & { puzzle?: number | null }): string {
  const query = new URLSearchParams()
  if (target.view && target.view !== 'today') query.set('view', target.view)
  if (target.trail?.phase) query.set('phase', target.trail.phase)
  if (target.trail?.theme) query.set('theme', target.trail.theme)
  if (target.state) query.set('state', target.state)
  if (target.page && target.page > 1) query.set('page', String(target.page))
  if (target.days && target.days !== 30) query.set('days', String(target.days))
  if (target.puzzle) query.set('puzzle', String(target.puzzle))
  const text = query.toString()
  return text ? `/treino?${text}` : '/treino'
}

const pad = (n: number) => String(n).padStart(2, '0')

/** Data do calendário local do usuário (AAAA-MM-DD): o servidor aceita no máximo 1 dia de diferença do UTC. */
export function localToday(now = new Date()): string {
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`
}

/** "2026-12-09" -> "09/12/2026" (sem passar por fuso). */
export function formatDay(day: string): string {
  const [year, month, date] = day.split('-')
  return `${date}/${month}/${year}`
}

/** Dias entre duas datas AAAA-MM-DD (positivo se `to` é depois). */
export function daysBetween(from: string, to: string): number {
  const parse = (day: string) => {
    const [y, m, d] = day.split('-').map(Number)
    return Date.UTC(y, m - 1, d)
  }
  return Math.round((parse(to) - parse(from)) / 86_400_000)
}

/** "amanhã", "em 3 dias", "hoje", "há 2 dias" */
export function relativeDay(day: string, today: string): string {
  const diff = daysBetween(today, day)
  if (diff === 0) return 'hoje'
  if (diff === 1) return 'amanhã'
  if (diff === -1) return 'ontem'
  return diff > 0 ? `em ${diff} dias` : `há ${-diff} dias`
}

export function progressText(progress: PuzzleItem['progress'], today: string): string {
  if (!progress) return 'Novo'
  const due = progress.due_on <= today ? 'vence hoje' : `volta ${relativeDay(progress.due_on, today)}`
  return `${STATE_LABEL[progress.state]} · caixa ${progress.box} de 5 · ${due}`
}

/** Posições da linha de solução: a inicial e uma por lance (para no primeiro lance inválido). */
export function lineFens(fen: string, line: MoveRef[]): string[] {
  const chess = new Chess(fen)
  const fens = [chess.fen()]
  for (const move of line) {
    try {
      chess.move({ from: move.uci.slice(0, 2), to: move.uci.slice(2, 4), promotion: move.uci[4] })
    } catch {
      break
    }
    fens.push(chess.fen())
  }
  return fens
}

/** "3... g6 4. Qf3 Nf6" a partir de quem joga e do número do lance (sem número se ele faltar). */
export function lineText(line: MoveRef[], color: 'white' | 'black', moveNumber: number | null): string {
  let number = moveNumber
  let white = color === 'white'
  return line
    .map((move, index) => {
      let prefix = ''
      if (number !== null && (white || index === 0)) prefix = `${number}${white ? '.' : '...'} `
      if (!white && number !== null) number += 1
      white = !white
      return prefix + move.san
    })
    .join(' ')
}

/** SAN de um lance UCI numa posição; null se for ilegal. */
export function sanOf(fen: string, uci: string): string | null {
  try {
    return new Chess(fen).move({ from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4] }).san
  } catch {
    return null
  }
}

/** Posição depois de um lance UCI; null se for ilegal. */
export function fenAfter(fen: string, uci: string): string | null {
  try {
    const chess = new Chess(fen)
    chess.move({ from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4] })
    return chess.fen()
  } catch {
    return null
  }
}
