import type { Tip, TipPriority, TrainingQueue, TrainingStats } from './api/types'
import { formatCount } from './format'

export const MINUTES_PER_REVIEW = 1
export const MINUTES_PER_NEW = 2
export const MINUTES_LAST_GAME = 5
export const STREAK_DAYS = 7
export const STREAK_DAYS_WINDOW = 30

const RANK: Record<TipPriority, number> = { high: 0, medium: 1, low: 2 }

export function topTip(tips: Tip[]): Tip | null {
  const active = tips.filter((tip) => tip.feedback !== 'dismissed')
  active.sort((a, b) => RANK[a.priority] - RANK[b.priority] || a.position - b.position)
  return active[0] ?? null
}

export function firstSentence(text: string): string {
  const flat = text.replace(/\s+/g, ' ').trim()
  const end = flat.search(/[.!?](\s|$)/)
  return end === -1 ? flat : flat.slice(0, end + 1)
}

export interface PlanItem {
  key: 'due' | 'new' | 'last-game'
  text: string
  minutes: number
  to: string
}

export function planItems(counts: TrainingQueue['counts'] | null, lastGameId: number | null): PlanItem[] {
  const items: PlanItem[] = []
  if (counts && counts.due > 0) {
    items.push({
      key: 'due',
      text: `Rever ${formatCount(counts.due, 'puzzle', 'puzzles')}`,
      minutes: counts.due * MINUTES_PER_REVIEW,
      to: '/treino',
    })
  }
  if (counts && counts.new_available > 0) {
    items.push({
      key: 'new',
      text: `Resolver ${formatCount(counts.new_available, 'puzzle novo', 'puzzles novos')}`,
      minutes: counts.new_available * MINUTES_PER_NEW,
      to: '/treino',
    })
  }
  if (lastGameId !== null) {
    items.push({
      key: 'last-game',
      text: 'Revisar a última partida',
      minutes: MINUTES_LAST_GAME,
      to: `/partidas/${lastGameId}`,
    })
  }
  return items
}

export function minutesText(minutes: number): string {
  return `cerca de ${minutes} min`
}

export interface StreakDot {
  date: string
  trained: boolean
}

export function streakDots(byDay: TrainingStats['by_day']): StreakDot[] {
  return byDay.slice(-STREAK_DAYS).map((day) => ({ date: day.date, trained: day.reviewed > 0 }))
}
