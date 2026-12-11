// Estado da tela de aberturas na URL: cor, linha, visão e filtros (mesmos nomes da API).
import { Chess } from 'chess.js'
import type { Color, MoveRef, PeriodFilters, RepertoireEntry } from './api/types'
import { readGameFilters } from './gameFilters'

/** Máximo de meios-lances de uma linha (docs/API.md). */
export const MAX_LINE = 40

export type OpeningsView = 'ranking' | 'tree' | 'repertoire' | 'deviations'

const UCI = /^[a-h][1-8][a-h][1-8][qrbn]?$/

export function readOpeningParams(params: URLSearchParams) {
  const color: Color = params.get('color') === 'black' ? 'black' : 'white'
  const { time_class, from, to } = readGameFilters(params)
  const filters: PeriodFilters = {
    ...(time_class && { time_class }),
    ...(from && { from }),
    ...(to && { to }),
  }
  // Ter o parâmetro `line`, mesmo vazio (posição inicial), é estar na árvore.
  const named = params.get('view')
  const view: OpeningsView =
    named === 'repertoire' || named === 'deviations'
      ? named
      : params.has('line')
        ? 'tree'
        : 'ranking'
  const page = Number(params.get('page'))
  return {
    color,
    filters,
    view,
    line: params.get('line') ?? '',
    move: params.get('move') ?? '',
    page: Number.isInteger(page) && page > 1 ? page : 1,
  }
}

interface LinkTarget {
  color: Color
  filters: PeriodFilters
  /** Informada (mesmo vazia), abre a árvore. */
  line?: string[]
  view?: 'repertoire' | 'deviations'
}

export function openingsLink({ color, filters, line, view }: LinkTarget): string {
  const query = new URLSearchParams({ color })
  if (line) query.set('line', line.join(','))
  if (view) query.set('view', view)
  for (const [name, value] of Object.entries(filters)) {
    if (value) query.set(name, value)
  }
  return `/aberturas?${query}`
}

export interface ParsedLine {
  moves: MoveRef[]
  fen: string
}

/** Refaz a linha da URL no tabuleiro; null se tiver lance ilegal ou for longa demais. */
export function parseLine(line: string): ParsedLine | null {
  const chess = new Chess()
  const ucis = line ? line.split(',') : []
  if (ucis.length > MAX_LINE) return null
  const moves: MoveRef[] = []
  for (const uci of ucis) {
    if (!UCI.test(uci)) return null
    try {
      const move = chess.move({ from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4] })
      if (`${move.from}${move.to}${move.promotion ?? ''}` !== uci) return null
      moves.push({ uci, san: move.san })
    } catch {
      return null
    }
  }
  return { moves, fen: chess.fen() }
}

/** Todos os lances legais da posição, em UCI e SAN. */
export function legalMoves(fen: string): MoveRef[] {
  return new Chess(fen)
    .moves({ verbose: true })
    .map((m) => ({ uci: `${m.from}${m.to}${m.promotion ?? ''}`, san: m.san }))
    .sort((a, b) => a.san.localeCompare(b.san))
}

/** "2. Bf4" ou "1... d5", pelo meio-lance (1 é o primeiro das brancas). */
export function plyNotation(ply: number, san: string): string {
  return `${Math.ceil(ply / 2)}${ply % 2 === 1 ? '.' : '...'} ${san}`
}

/** "1. d4 d5 2. Bf4" */
export function lineNotation(moves: MoveRef[]): string {
  return moves
    .map((move, i) => (i % 2 === 0 ? `${i / 2 + 1}. ${move.san}` : move.san))
    .join(' ')
}

export interface RepertoireProgress {
  marks: number
  followed: number
  deviated: number
}

const startsWith = (path: string[], prefix: string[]) => prefix.every((uci, index) => path[index] === uci)

/**
 * Quanto do repertório marcado cai nesta abertura: conta as marcas cujo caminho (posição + lance marcado)
 * é parte da linha da abertura ou continua depois dela, e soma as partidas que seguiram ou saíram.
 */
export function repertoireProgress(line: string[], entries: RepertoireEntry[]): RepertoireProgress {
  const progress: RepertoireProgress = { marks: 0, followed: 0, deviated: 0 }
  for (const entry of entries) {
    const path = [...entry.line.map((move) => move.uci), entry.move.uci]
    if (!startsWith(line, path) && !startsWith(path, line)) continue
    progress.marks += 1
    progress.followed += entry.followed
    progress.deviated += entry.deviated
  }
  return progress
}
