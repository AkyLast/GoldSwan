import type { GameItem, GameMove, Phase } from './api/types'
import { ERROR_CLASSES, classInfo, isClassId } from './classes'

export const PHASES: { value: Phase; label: string }[] = [
  { value: 'opening', label: 'Abertura' },
  { value: 'middlegame', label: 'Meio de jogo' },
  { value: 'endgame', label: 'Final' },
]

export interface PhaseLoss {
  phase: Phase
  label: string
  moves: number
  loss: number
}

/** Pontos de chance de vitória que o usuário perdeu em cada fase (soma das perdas dos lances dele). */
export function phaseLosses(moves: GameMove[]): PhaseLoss[] {
  return PHASES.map(({ value, label }) => {
    const own = moves.filter((m) => m.by_user && m.phase === value)
    const loss = own.reduce((total, m) => total + (m.win_chance_loss ?? 0), 0)
    return { phase: value, label, moves: own.length, loss: Math.round(loss * 10) / 10 }
  })
}

export interface ClassCount {
  id: string
  label: string
  you: number
  opponent: number
}

export interface ClassCounts {
  rows: ClassCount[]
  opponentKnown: boolean
}

/** Quantos lances de cada classe, dele e do adversário; sem classe do adversário nos dados, ele fica "sem dados". */
export function classCounts(moves: GameMove[]): ClassCounts {
  const rows = ERROR_CLASSES.map((id) => ({
    id,
    label: classInfo(id).label,
    you: moves.filter((m) => m.by_user && m.classification === id).length,
    opponent: moves.filter((m) => !m.by_user && m.classification === id).length,
  }))
  const opponentKnown = moves.some((m) => !m.by_user && isClassId(m.classification))
  return { rows, opponentKnown }
}

/** Os lances do usuário que mais custaram, do pior para o menos pior. */
export function criticalMoments(moves: GameMove[], count = 3): GameMove[] {
  return moves
    .filter((m) => m.by_user && m.classification && (m.win_chance_loss ?? 0) > 0)
    .sort((a, b) => (b.win_chance_loss ?? 0) - (a.win_chance_loss ?? 0) || a.ply - b.ply)
    .slice(0, count)
}

/** Frase sobre a abertura, por regra: o que foi jogado e se o primeiro erro veio nela. */
export function openingSentence(game: Pick<GameItem, 'opening_name' | 'eco'>, moves: GameMove[]): string {
  const name = game.eco ? `${game.opening_name} (${game.eco})` : game.opening_name
  const own = moves.filter((m) => m.by_user && m.phase === 'opening')
  if (own.length === 0) return `Abertura: ${name}.`
  const first = own.find((m) => m.classification)
  if (!first) return `Abertura: ${name}. Você passou por ela sem erros marcados.`
  return `Abertura: ${name}. Seu primeiro erro foi no lance ${first.move_number} (${first.san}), ainda na abertura.`
}
