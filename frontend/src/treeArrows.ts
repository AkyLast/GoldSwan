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
  engineSans: string[]
  playedSans: string[]
}

type NamedMove = { uci: string; san: string }

const spokenArrow = (role: 'engine' | 'played', san: string, userToMove: boolean) =>
  role === 'engine'
    ? `Seta verde de melhor lance do motor para ${userToMove ? 'você' : 'o adversário'}, ${san}`
    : `Seta azul de ${userToMove ? 'lance que você mais jogou' : 'lance mais jogado pelo adversário'}, ${san}`

export function treeArrows(
  engine: readonly NamedMove[],
  played: readonly NamedMove[],
  focus: string | null,
  userToMove: boolean,
): TreeArrowSet {
  const engineUcis = new Set(engine.map((move) => move.uci))
  const blue = played.filter((move) => !engineUcis.has(move.uci))
  const entries = [
    ...engine.map((move) => ({ ...move, role: 'engine' as const })),
    ...blue.map((move) => ({ ...move, role: 'played' as const })),
  ]
  const focused = focus !== null && entries.some((entry) => entry.uci === focus)
  return {
    arrows: entries.map(({ uci, san, role }) => ({
      ...uciSquares(uci),
      role,
      spoken: spokenArrow(role, san, userToMove),
      dimmed: focused && uci !== focus,
    })),
    engineSans: engine.map((move) => move.san),
    playedSans: blue.map((move) => move.san),
  }
}

export interface ArrowGroup {
  role: 'engine' | 'played'
  text: string
}

export function treeArrowLegend(
  { engineSans, playedSans }: Pick<TreeArrowSet, 'engineSans' | 'playedSans'>,
  userToMove: boolean,
): ArrowGroup[] {
  const groups: ArrowGroup[] = []
  if (engineSans.length > 0) groups.push({ role: 'engine', text: `Motor: ${engineSans.join(', ')}` })
  if (playedSans.length > 0) {
    const who = userToMove ? 'Mais jogados' : 'Mais jogados pelo adversário'
    groups.push({ role: 'played', text: `${who}: ${playedSans.join(', ')}` })
  }
  return groups
}
