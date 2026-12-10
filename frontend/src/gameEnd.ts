// Como uma partida termina: motivos e textos em pt-BR, usados pelo banner e pela lista de partidas.
import type { Result } from './api/types'

export type EndReason =
  | 'checkmate'
  | 'stalemate'
  | 'threefold'
  | 'fifty_moves'
  | 'insufficient_material'
  | 'timeout'
  | 'timeout_draw'
  | 'resignation'
  | 'agreement'

/** "por xeque-mate", "por tempo esgotado"... */
export const END_REASON_TEXT: Record<EndReason, string> = {
  checkmate: 'por xeque-mate',
  stalemate: 'por afogamento',
  threefold: 'por repetição tripla',
  fifty_moves: 'pela regra dos 50 lances',
  insufficient_material: 'por material insuficiente',
  timeout: 'por tempo esgotado',
  timeout_draw: 'por tempo esgotado, sem material de mate do outro lado',
  resignation: 'por desistência',
  agreement: 'por acordo',
}

export const OUTCOME_TITLE: Record<Result, string> = {
  win: 'Você venceu',
  draw: 'Empate',
  loss: 'Você perdeu',
}

/** Símbolos que acompanham a cor: o resultado não depende só dela. */
export const OUTCOME_SYMBOL: Record<Result, string> = { win: '✓', draw: '=', loss: '✗' }
