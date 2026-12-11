// Estado da tela Jogar na URL (ADR-009): modo, configuração do bot e, no tabuleiro livre, a linha jogada.
import type { Color } from '../api/types'
import type { BotLevel } from './bot'
import { replay, START_FEN, validFen } from './rules'

export type PlayMode = 'free' | 'bot'
export type ColorChoice = Color | 'random'

export interface ClockSpec {
  /** Minutos para cada lado. */
  minutes: number
  /** Segundos acrescentados a cada lance. */
  increment: number
}

/** Níveis aproximados: nunca "rating" (a escala do Stockfish não é a do Chess.com). */
export const LEVELS: BotLevel[] = [400, 600, 800, 1000, 1200, 1320, 1500, 1700, 1900, 2100, 2300, 2500, 2700, 2900, 3190, 'max']
export const DEFAULT_LEVEL: BotLevel = 800

export const levelLabel = (level: BotLevel): string => (level === 'max' ? 'Máximo' : `Nível aprox. ${level}`)

const PERSONALITY: { upTo: number; text: string }[] = [
  { upTo: 600, text: 'Joga depressa e deixa peças soltas. Bom para pegar o jeito.' },
  { upTo: 1000, text: 'Sabe o básico, mas ainda cai em armadilhas de um lance.' },
  { upTo: 1500, text: 'Segura a posição e erra quando a tática passa de dois lances.' },
  { upTo: 1900, text: 'Calcula com cuidado e cobra os erros de abertura.' },
  { upTo: 2500, text: 'Erra pouco: cada imprecisão sua vira vantagem dele.' },
  { upTo: Infinity, text: 'Quase sem erros táticos, joga como um motor.' },
]

/** Uma frase própria de cada faixa de nível; não é promessa de força nem de rating. */
export const levelPersonality = (level: BotLevel): string =>
  level === 'max' ? 'A força total do motor, sem concessões.' : PERSONALITY.find((band) => level <= band.upTo)!.text

export const CLOCK_PRESETS: ClockSpec[] = [
  { minutes: 1, increment: 0 },
  { minutes: 3, increment: 2 },
  { minutes: 5, increment: 0 },
  { minutes: 10, increment: 0 },
  { minutes: 15, increment: 10 },
  { minutes: 30, increment: 0 },
]

export const clockLabel = (clock: ClockSpec | null): string =>
  clock === null ? 'Sem relógio' : `${clock.minutes} min${clock.increment ? ` + ${clock.increment} s` : ''}`

export const clockKey = (clock: ClockSpec): string => `${clock.minutes}+${clock.increment}`

export function parseClock(value: string | null): ClockSpec | null {
  const match = value?.match(/^(\d{1,3})\+(\d{1,2})$/)
  if (!match) return null
  const [minutes, increment] = [Number(match[1]), Number(match[2])]
  return minutes >= 1 && minutes <= 180 && increment <= 60 ? { minutes, increment } : null
}

/** Quantos lances cabem na URL do tabuleiro livre. */
export const MAX_FREE_PLIES = 400

export interface PlayParams {
  mode: PlayMode
  level: BotLevel
  color: ColorChoice
  clock: ClockSpec | null
  undo: boolean
  hint: boolean
  eval: boolean
  /** Tabuleiro livre: posição inicial própria (padrão: a inicial do xadrez). */
  fen: string
  /** A URL trazia uma posição inicial inválida: voltou à padrão (a tela avisa). */
  fenInvalid: boolean
  /** Tabuleiro livre: lances em UCI (só os legais). */
  line: string[]
  /** Tabuleiro livre: lance mostrado (0 = posição inicial); padrão o último. */
  ply: number
  /** Tabuleiro virado para as pretas. */
  flip: boolean
}

export function readPlayParams(params: URLSearchParams): PlayParams {
  const levelText = params.get('level')
  const level: BotLevel =
    levelText === 'max'
      ? 'max'
      : LEVELS.includes(Number(levelText)) && levelText !== null
        ? Number(levelText)
        : DEFAULT_LEVEL
  const colorText = params.get('color')
  const color: ColorChoice = colorText === 'black' || colorText === 'random' ? colorText : 'white'

  const fenParam = params.get('fen')
  const fenOk = fenParam !== null && fenParam.length <= 100 && validFen(fenParam)
  const fen = fenOk ? fenParam : START_FEN
  const lineText = params.get('line')
  const wanted = lineText && (fenOk || fenParam === null) ? lineText.split(',').slice(0, MAX_FREE_PLIES) : []
  // Só os lances legais valem: a URL mexida à mão não quebra a tela.
  const line = replay(fen, wanted).plies.map((ply) => ply.uci)
  const plyText = params.get('ply')
  const asked = plyText !== null && /^\d{1,4}$/.test(plyText) ? Number(plyText) : line.length

  return {
    mode: params.get('mode') === 'bot' ? 'bot' : 'free',
    level,
    color,
    clock: parseClock(params.get('clock')),
    undo: params.get('undo') === '1',
    hint: params.get('hint') === '1',
    eval: params.get('eval') === '1',
    fen,
    fenInvalid: fenParam !== null && !fenOk,
    line,
    ply: Math.min(asked, line.length),
    flip: params.get('flip') === '1',
  }
}

/** Só o que difere do padrão entra na URL. */
export function playLink(state: Partial<PlayParams>): string {
  const query = new URLSearchParams()
  if (state.mode === 'bot') query.set('mode', 'bot')
  if (state.mode === 'bot') {
    if (state.level !== undefined && state.level !== DEFAULT_LEVEL) query.set('level', String(state.level))
    if (state.color && state.color !== 'white') query.set('color', state.color)
    if (state.clock) query.set('clock', clockKey(state.clock))
    if (state.undo) query.set('undo', '1')
    if (state.hint) query.set('hint', '1')
    if (state.eval) query.set('eval', '1')
  } else {
    if (state.fen && state.fen !== START_FEN) query.set('fen', state.fen)
    if (state.line?.length) query.set('line', state.line.join(','))
    if (state.line && state.ply !== undefined && state.ply !== state.line.length) query.set('ply', String(state.ply))
    if (state.flip) query.set('flip', '1')
  }
  const text = query.toString()
  return text ? `/jogar?${text}` : '/jogar'
}
