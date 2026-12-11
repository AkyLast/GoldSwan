// Regras da partida local (tabuleiro livre e contra o bot): repetição de lances, fim de partida e PGN.
// Tudo puro e sem rede: o chess.js decide o que é legal e quando a partida acaba.
import { Chess, validateFen, type Move, type Square } from 'chess.js'
import type { Color } from '../api/types'
import type { EndReason } from '../gameEnd'

export const START_FEN = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1'

/** Lances da UCI "e2e4"/"e7e8q" (promoção é a quinta letra). */
export const UCI_MOVE = /^[a-h][1-8][a-h][1-8][qrbn]?$/

export interface GameEnd {
  reason: EndReason
  /** Quem venceu; nulo em empate. */
  winner: Color | null
}

export interface Ply {
  uci: string
  san: string
  /** Posição depois do lance. */
  fen: string
  color: Color
}

export interface Replayed {
  plies: Ply[]
  /** Posição depois do último lance repetido. */
  fen: string
  turn: Color
  /** Fim de partida pelas regras (nunca por tempo, desistência ou acordo). */
  end: GameEnd | null
  /** Primeiro lance que não coube (ilegal), se houver. */
  invalidAt: number | null
}

const colorOf = (turn: 'w' | 'b'): Color => (turn === 'w' ? 'white' : 'black')
const other = (color: Color): Color => (color === 'white' ? 'black' : 'white')
export { other as opposite }

const FEN_REASONS: [RegExp, (match: RegExpMatchArray) => string][] = [
  [/six space-delimited fields/, () => 'a FEN precisa de seis campos separados por espaço'],
  [/move number/, () => 'o número do lance precisa ser um inteiro positivo'],
  [/half move/, () => 'o contador de meio-lances precisa ser um inteiro, zero ou mais'],
  [/en-passant/, () => 'en passant impossível'],
  [/castling availability/, () => 'o campo de roque só aceita K, Q, k, q ou -'],
  [/side-to-move/, () => 'a vez precisa ser w ou b'],
  [/8 '\/'-delimited rows/, () => 'o tabuleiro precisa de 8 fileiras separadas por /'],
  [/consecutive number/, () => 'dois números seguidos na mesma fileira'],
  [/invalid piece/, () => 'letra de peça desconhecida'],
  [/too many squares/, () => 'cada fileira precisa somar 8 casas'],
  [/pawns are on the edge rows/, () => 'peão na primeira ou na última fileira'],
  [/missing (white|black) king/, ([, color]) => `falta o rei das ${color === 'white' ? 'brancas' : 'pretas'}`],
  [/too many (white|black) kings/, ([, color]) => `mais de um rei das ${color === 'white' ? 'brancas' : 'pretas'}`],
]

/** Por que a posição não é válida (como no back: posição ilegal), ou nulo se é. */
export function fenProblem(fen: string): string | null {
  const checked = validateFen(fen)
  if (!checked.ok) {
    for (const [pattern, reason] of FEN_REASONS) {
      const match = checked.error?.match(pattern)
      if (match) return reason(match)
    }
    return 'FEN malformada'
  }
  const [placement, active, castling, enPassant] = fen.trim().split(/\s+/)
  const count: Record<string, number> = {}
  for (const letter of placement) count[letter] = (count[letter] ?? 0) + 1
  for (const [pawns, queens, rooks, bishops, knights] of [
    [count.P ?? 0, count.Q ?? 0, count.R ?? 0, count.B ?? 0, count.N ?? 0],
    [count.p ?? 0, count.q ?? 0, count.r ?? 0, count.b ?? 0, count.n ?? 0],
  ]) {
    if (pawns > 8) return 'mais de oito peões'
    const promoted = Math.max(0, queens - 1) + Math.max(0, rooks - 2) + Math.max(0, bishops - 2) + Math.max(0, knights - 2)
    if (promoted > 8 - pawns) return 'peças demais para os peões que faltam'
  }
  let chess: Chess
  try {
    chess = new Chess(fen)
  } catch {
    return 'FEN malformada'
  }
  const at = (square: Square) => chess.get(square)
  for (const flag of castling === '-' ? '' : castling) {
    const [king, rook, color] =
      flag === 'K' ? (['e1', 'h1', 'w'] as const)
      : flag === 'Q' ? (['e1', 'a1', 'w'] as const)
      : flag === 'k' ? (['e8', 'h8', 'b'] as const)
      : (['e8', 'a8', 'b'] as const)
    if (at(king)?.type !== 'k' || at(king)?.color !== color || at(rook)?.type !== 'r' || at(rook)?.color !== color) {
      return 'roque sem rei ou sem torre no lugar'
    }
  }
  if (enPassant !== '-') {
    const whiteToMove = active === 'w'
    const file = enPassant[0]
    const [target, passed, origin] = whiteToMove ? [6, 5, 7] : [3, 4, 2]
    const pawn = at(`${file}${passed}` as Square)
    if (
      enPassant[1] !== String(target) ||
      at(enPassant as Square) ||
      at(`${file}${origin}` as Square) ||
      pawn?.type !== 'p' ||
      pawn.color !== (whiteToMove ? 'b' : 'w')
    ) {
      return 'en passant impossível'
    }
  }
  const waiting = active === 'w' ? 'b' : 'w'
  const king = chess
    .board()
    .flat()
    .find((piece) => piece?.type === 'k' && piece.color === waiting)
  if (king && chess.isAttacked(king.square, active as 'w' | 'b')) return 'o lado que não joga está em xeque'
  return null
}

/** Posição inicial válida? (para o parâmetro `fen` da URL) */
export const validFen = (fen: string): boolean => fenProblem(fen) === null

/** Fim de partida pelas regras na posição atual do `chess`, ou nulo se segue. */
export function ruleEnd(chess: Chess): GameEnd | null {
  if (chess.isCheckmate()) return { reason: 'checkmate', winner: other(colorOf(chess.turn())) }
  if (chess.isStalemate()) return { reason: 'stalemate', winner: null }
  if (chess.isInsufficientMaterial()) return { reason: 'insufficient_material', winner: null }
  if (chess.isThreefoldRepetition()) return { reason: 'threefold', winner: null }
  if (chess.isDrawByFiftyMoves()) return { reason: 'fifty_moves', winner: null }
  return null
}

/** Refaz a partida lance a lance a partir de `startFen`; para no primeiro lance ilegal. */
export function replay(startFen: string, ucis: readonly string[]): Replayed {
  const chess = new Chess(startFen)
  const plies: Ply[] = []
  let invalidAt: number | null = null
  for (const [index, uci] of ucis.entries()) {
    let move: Move | null = null
    if (UCI_MOVE.test(uci)) {
      try {
        move = chess.move({ from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4] })
      } catch {
        move = null
      }
    }
    if (!move) {
      invalidAt = index
      break
    }
    plies.push({ uci, san: move.san, fen: chess.fen(), color: move.color === 'w' ? 'white' : 'black' })
  }
  return { plies, fen: chess.fen(), turn: colorOf(chess.turn()), end: ruleEnd(chess), invalidAt }
}

/**
 * Existe alguma sequência de lances legais em que `color` dá mate? (regra FIDE do tempo esgotado)
 * Não existe só com rei sozinho, com rei e uma peça menor contra rei sozinho, ou quando só há bispos da mesma cor.
 */
export function canMate(fen: string, color: Color): boolean {
  const letter = color === 'white' ? 'w' : 'b'
  const chess = new Chess(fen)
  const board = chess.board().flat()
  const mine = board.filter((piece) => piece && piece.color === letter && piece.type !== 'k')
  if (mine.length === 0) return false
  const theirs = board.filter((piece) => piece && piece.color !== letter && piece.type !== 'k')
  if (theirs.length === 0 && mine.length === 1 && (mine[0]!.type === 'n' || mine[0]!.type === 'b')) return false
  const others = [...mine, ...theirs]
  if (others.every((piece) => piece!.type === 'b')) {
    const shades = new Set(others.map((piece) => chess.squareColor(piece!.square)))
    if (shades.size === 1) return false
  }
  return true
}

/** Estourou o tempo de `loser`: ganha o outro, salvo se ele não tem como dar mate de forma alguma (empate). */
export function timeoutEnd(fen: string, loser: Color): GameEnd {
  const winner = other(loser)
  return canMate(fen, winner) ? { reason: 'timeout', winner } : { reason: 'timeout_draw', winner: null }
}

const RESULT_TAG: Record<string, string> = { white: '1-0', black: '0-1', none: '1/2-1/2' }

/** PGN para copiar: lances, resultado e, se a posição inicial não é a padrão, SetUp e FEN. */
export function toPgn(
  startFen: string,
  ucis: readonly string[],
  options: { white?: string; black?: string; end?: GameEnd | null; date?: Date; event?: string } = {},
): string {
  const chess = new Chess(startFen)
  for (const uci of ucis) chess.move({ from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4] })
  const { end, date = new Date() } = options
  const pad = (n: number) => String(n).padStart(2, '0')
  const result = end ? RESULT_TAG[end.winner ?? 'none'] : '*'
  chess.setHeader('Event', options.event ?? 'Partida do Treinador')
  chess.setHeader('Site', 'Treinador de Xadrez')
  chess.setHeader('Date', `${date.getFullYear()}.${pad(date.getMonth() + 1)}.${pad(date.getDate())}`)
  chess.setHeader('White', options.white ?? 'Brancas')
  chess.setHeader('Black', options.black ?? 'Pretas')
  chess.setHeader('Result', result)
  const pgn = chess.pgn()
  // O chess.js já escreve SetUp e FEN quando a posição inicial não é a padrão.
  return pgn.endsWith(result) || result === '*' ? pgn : `${pgn} ${result}`
}
