// Contrato entre a tela de jogo e quem escolhe os lances do adversário (o back, na etapa 12).
// A tela só conhece esta interface: trocar o adaptador não muda mais nada.
import type { Color } from '../api/types'

/** Nível aproximado de força (rótulo, nunca rating) ou o máximo do motor. */
export type BotLevel = number | 'max'

export interface BotClock {
  whiteMs: number
  blackMs: number
  incrementMs: number
}

export interface BotRequest {
  /** Lances jogados até agora, em UCI, a partir de `startFen`. */
  moves: string[]
  startFen: string
  level: BotLevel
  /** Cor que o bot joga. */
  color: Color
  /** Relógio atual; ausente na partida sem relógio. */
  clock?: BotClock
}

export interface BotMove {
  uci: string
  thinkingMs: number
}

export interface BotCapabilities {
  /** Desfazer o último lance (do bot e o seu) no modo treino. */
  undo: boolean
  /** Pedir dica de lance. */
  hint: boolean
  /** Mostrar a avaliação da posição. */
  eval: boolean
}

export interface BotEvaluation {
  cp?: number | null
  mate?: number | null
  winPct?: number | null
}

export interface BotPlayer {
  id: string
  /** Como aparece para a pessoa. */
  label: string
  /** Falso quando o bot não pode jogar de verdade (o preparo aparece, o botão Jogar explica). */
  available: boolean
  /** Por que não está disponível, ou aviso sobre o adaptador. */
  note?: string
  capabilities: BotCapabilities
  /** Escolhe um lance. Cancelável: com `signal` abortado a promessa rejeita com `BotAbortError`. */
  requestMove(request: BotRequest, signal: AbortSignal): Promise<BotMove>
  /** O bot aceita o empate proposto? */
  offerDraw(request: BotRequest, signal: AbortSignal): Promise<{ accepted: boolean }>
  /** Dica de lance para quem joga `request.color` (só se `capabilities.hint`). */
  hint?(request: BotRequest, signal: AbortSignal): Promise<{ uci: string }>
  /** Avaliação da posição, do ponto de vista das brancas (só se `capabilities.eval`). */
  evaluate?(request: BotRequest, signal: AbortSignal): Promise<BotEvaluation>
}

export class BotAbortError extends Error {
  constructor() {
    super('A consulta ao bot foi cancelada.')
    this.name = 'BotAbortError'
  }
}

export const BOTS_UNAVAILABLE = 'Os bots ainda não estão disponíveis nesta versão. Use o tabuleiro livre.'

export class BotUnavailableError extends Error {
  constructor(message = BOTS_UNAVAILABLE) {
    super(message)
    this.name = 'BotUnavailableError'
  }
}

export const isAbort = (error: unknown): boolean =>
  error instanceof BotAbortError || (error instanceof DOMException && error.name === 'AbortError')

/** Espera `ms` ou até o sinal abortar (aí rejeita com `BotAbortError`); para adaptadores. */
export function waitOrAbort(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal.aborted) return reject(new BotAbortError())
    const timer = setTimeout(() => {
      signal.removeEventListener('abort', onAbort)
      resolve()
    }, ms)
    const onAbort = () => {
      clearTimeout(timer)
      reject(new BotAbortError())
    }
    signal.addEventListener('abort', onAbort, { once: true })
  })
}

/** Produção: o back dos bots ainda não existe. A tela de preparo aparece completa; jogar explica o porquê. */
export const unavailableBot: BotPlayer = {
  id: 'unavailable',
  label: 'Bots',
  available: false,
  note: BOTS_UNAVAILABLE,
  capabilities: { undo: false, hint: false, eval: false },
  requestMove: () => Promise.reject(new BotUnavailableError()),
  offerDraw: () => Promise.reject(new BotUnavailableError()),
}
