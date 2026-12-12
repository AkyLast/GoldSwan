import type { GameDetail, GameItem, GameMove, MoveClassId, Phase } from './api/types'
import { API_CLASS_ORDER, ERROR_CLASSES, classInfo, isClassId } from './classes'

export const PHASES: { value: Phase; label: string }[] = [
  { value: 'opening', label: 'Abertura' },
  { value: 'middlegame', label: 'Meio de jogo' },
  { value: 'endgame', label: 'Final' },
]

export interface PhaseLoss {
  phase: Phase
  label: string
  moves: number
  /** Perda média por lance do usuário na fase, em pontos de chance de vitória (sem arredondar). */
  loss: number
}

/** Perda média por lance, por fase: a soma passaria de 100 e não diria "quanto" de nada. */
export function phaseLosses(moves: GameMove[]): PhaseLoss[] {
  return PHASES.map(({ value, label }) => {
    const own = moves.filter((m) => m.by_user && m.phase === value)
    const total = own.reduce((sum, m) => sum + (m.win_chance_loss ?? 0), 0)
    return { phase: value, label, moves: own.length, loss: own.length === 0 ? 0 : total / own.length }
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

/**
 * Quantos lances de cada classe, dele e do adversário. Com a análise completa (`review.available`)
 * usa as contagens do servidor, nas nove classes e na ordem de `class_rules.order`; senão, as três
 * classes de erro contadas dos lances, e o adversário fica "sem dados" quando não vem classificado.
 */
export function classCounts(detail: Pick<GameDetail, 'moves' | 'review' | 'class_rules'>): ClassCounts {
  const counts = detail.review?.available ? detail.review.counts : null
  if (counts) {
    const order = detail.class_rules?.order?.length ? detail.class_rules.order : API_CLASS_ORDER
    const rows = order.map((id) => ({
      id,
      label: classInfo(id).label,
      you: counts.user[id as MoveClassId] ?? 0,
      opponent: counts.opponent[id as MoveClassId] ?? 0,
    }))
    return { rows, opponentKnown: true }
  }
  const { moves } = detail
  const rows = ERROR_CLASSES.map((id) => ({
    id,
    label: classInfo(id).label,
    you: moves.filter((m) => m.by_user && m.classification === id).length,
    opponent: moves.filter((m) => !m.by_user && m.classification === id).length,
  }))
  const opponentKnown = moves.some((m) => !m.by_user && isClassId(m.classification))
  return { rows, opponentKnown }
}

export const formatAccuracy = (value: number) => `${value.toLocaleString('pt-BR', { minimumFractionDigits: 1, maximumFractionDigits: 1 })}%`

export const spokenAccuracy = (value: number) => `${formatAccuracy(value).slice(0, -1)} por cento`

/** "Precisão: 91,1% (você) · 79,2% (adversário)"; some quando a API não traz nenhuma (só vem no detalhe, análise concluída). */
export function accuracySentence(accuracy: { user: number | null; opponent: number | null } | null | undefined): string | null {
  const parts = [
    typeof accuracy?.user === 'number' ? `${formatAccuracy(accuracy.user)} (você)` : null,
    typeof accuracy?.opponent === 'number' ? `${formatAccuracy(accuracy.opponent)} (adversário)` : null,
  ].filter((part): part is string => part !== null)
  return parts.length > 0 ? `Precisão: ${parts.join(' · ')}` : null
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
