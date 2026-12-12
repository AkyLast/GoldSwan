import type { BestMove, PositionEval, TreeMove } from './api/types'
import type { BoardArrow } from './components/Board'
import { uciSquares } from './chess'

export const MAX_TREE_ARROWS = 3

export function engineMoveList(position: PositionEval | null | undefined): BestMove[] {
  if (position?.status !== 'ready' || position.terminal) return []
  return position.best_moves.slice(0, MAX_TREE_ARROWS)
}

export function mostPlayed(moves: readonly TreeMove[] | undefined): TreeMove[] {
  return (moves ?? [])
    .filter((move) => move.games > 0)
    .map((move, index) => ({ move, index }))
    .sort((a, b) => b.move.games - a.move.games || a.index - b.index)
    .slice(0, MAX_TREE_ARROWS)
    .map(({ move }) => move)
}

export interface TreeArrowSet {
  arrows: BoardArrow[]
  hasEngine: boolean
  hasPlayed: boolean
}

export function treeArrows(
  engine: readonly Pick<BestMove, 'uci'>[],
  played: readonly Pick<TreeMove, 'uci'>[],
  focus: string | null,
): TreeArrowSet {
  const engineUcis = new Set(engine.map((move) => move.uci))
  const entries: { uci: string; role: 'engine' | 'played' }[] = [
    ...engine.map((move) => ({ uci: move.uci, role: 'engine' as const })),
    ...played.filter((move) => !engineUcis.has(move.uci)).map((move) => ({ uci: move.uci, role: 'played' as const })),
  ]
  const focused = focus !== null && entries.some((entry) => entry.uci === focus)
  return {
    arrows: entries.map(({ uci, role }) => ({ ...uciSquares(uci), role, dimmed: focused && uci !== focus })),
    hasEngine: engine.length > 0,
    hasPlayed: entries.some((entry) => entry.role === 'played'),
  }
}

export function treeArrowLegend({ hasEngine, hasPlayed }: Pick<TreeArrowSet, 'hasEngine' | 'hasPlayed'>, userToMove: boolean): string | null {
  const parts = [
    hasEngine ? 'Seta verde: melhores lances do motor.' : null,
    hasPlayed ? (userToMove ? 'Seta azul: lances que você mais jogou aqui.' : 'Seta azul: lances que o adversário mais jogou aqui.') : null,
  ].filter((part): part is string => part !== null)
  return parts.length > 0 ? parts.join(' ') : null
}
