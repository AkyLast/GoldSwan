// Textos e conversões de xadrez usados pelo tabuleiro, pela lista de lances e pelo gráfico.
import { Chess, type PieceSymbol } from 'chess.js'
import type { Classification, Color, GameItem, GameMove, Result, TimeClass } from './api/types'
import { CLASS_INFO } from './classes'
import { formatCount } from './format'

/** As três classes que os dados atuais trazem; vêm do mapa único em `classes.ts`. */
export const CLASSIFICATIONS: Record<Classification, { symbol: string; label: string }> = {
  inaccuracy: { symbol: CLASS_INFO.inaccuracy.symbol, label: CLASS_INFO.inaccuracy.label },
  mistake: { symbol: CLASS_INFO.mistake.symbol, label: CLASS_INFO.mistake.label },
  blunder: { symbol: CLASS_INFO.blunder.symbol, label: CLASS_INFO.blunder.label },
}

export const RESULT_LABEL: Record<Result, string> = {
  win: 'Vitória',
  draw: 'Empate',
  loss: 'Derrota',
}

export const COLOR_NAME: Record<Color, string> = { white: 'brancas', black: 'pretas' }

export const TIME_CLASS_LABEL: Record<TimeClass, string> = {
  bullet: 'Bullet',
  blitz: 'Blitz',
  rapid: 'Rápida',
  daily: 'Diária',
}

export function formatChance(value: number): string {
  return `${value.toLocaleString('pt-BR', { maximumFractionDigits: 1 })}%`
}

/** Sempre com uma casa ("55,0%"), como o back manda `win_pct`. */
export function formatChanceExact(value: number): string {
  return `${value.toLocaleString('pt-BR', { minimumFractionDigits: 1, maximumFractionDigits: 1 })}%`
}

/** "1 imprecisão", "2 erros", "0 capivaradas" */
export function errorCounts({ inaccuracies, mistakes, blunders }: NonNullable<GameItem['errors']>) {
  return {
    inaccuracies: formatCount(inaccuracies, 'imprecisão', 'imprecisões'),
    mistakes: formatCount(mistakes, 'erro', 'erros'),
    blunders: formatCount(blunders, 'capivarada', 'capivaradas'),
  }
}

/** O resumo dos erros do usuário: com a análise completa vem de `review.counts` (as quatro classes de erro), senão de `errors`. */
export function errorSummary(
  errors: NonNullable<GameItem['errors']>,
  review?: { available: boolean; counts: { user: Partial<Record<string, number>> } | null },
): string {
  const user = review?.available ? review.counts?.user : null
  if (!user) return Object.values(errorCounts(errors)).join(', ')
  return [
    formatCount(user.inaccuracy ?? 0, 'imprecisão', 'imprecisões'),
    formatCount(user.missed_opportunity ?? 0, 'oportunidade perdida', 'oportunidades perdidas'),
    formatCount(user.mistake ?? 0, 'erro', 'erros'),
    formatCount(user.blunder ?? 0, 'capivarada', 'capivaradas'),
  ].join(', ')
}

/** "3... Nf6" ou "4. Qxf7#" */
export function notation(move: Pick<GameMove, 'move_number' | 'color' | 'san'>): string {
  return `${move.move_number}${move.color === 'white' ? '.' : '...'} ${move.san}`
}

/** Casas de origem e destino de um lance UCI ("e2e4", "e7e8q"). */
export function uciSquares(uci: string): { from: string; to: string } {
  return { from: uci.slice(0, 2), to: uci.slice(2, 4) }
}

const PIECE_NAMES: [PieceSymbol, string][] = [
  ['k', 'rei'],
  ['q', 'dama'],
  ['r', 'torre'],
  ['b', 'bispo'],
  ['n', 'cavalo'],
  ['p', 'peão'],
]

/** Descrição da posição para quem usa leitor de tela. */
export function describePosition(fen: string): string {
  let chess: Chess
  try {
    chess = new Chess(fen)
  } catch {
    return ''
  }
  const pieces = chess.board().flat()
  const side = (color: 'w' | 'b') =>
    PIECE_NAMES.flatMap(([type, name]) => {
      const squares = pieces.filter((p) => p?.color === color && p.type === type).map((p) => p!.square)
      return squares.length ? [`${name} ${squares.sort().join(' ')}`] : []
    }).join(', ')
  const turn = chess.turn() === 'w' ? 'brancas' : 'pretas'
  return `Brancas: ${side('w')}. Pretas: ${side('b')}. Vez das ${turn}.`
}
