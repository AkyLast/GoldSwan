import type { TrainingStats } from './api/types'

export const WEEK_LETTERS = ['S', 'T', 'Q', 'Q', 'S', 'S', 'D'] as const
const WEEKDAY_NAMES = ['segunda-feira', 'terça-feira', 'quarta-feira', 'quinta-feira', 'sexta-feira', 'sábado', 'domingo'] as const

export interface WeekCell {
  date: string
  letter: (typeof WEEK_LETTERS)[number]
  weekday: (typeof WEEKDAY_NAMES)[number]
  trained: boolean
  today: boolean
  future: boolean
}

const pad = (value: number) => String(value).padStart(2, '0')

function parseDay(day: string): Date {
  const [year, month, date] = day.split('-').map(Number)
  return new Date(Date.UTC(year, month - 1, date))
}

function isoDay(moment: Date): string {
  return `${moment.getUTCFullYear()}-${pad(moment.getUTCMonth() + 1)}-${pad(moment.getUTCDate())}`
}

export function weekCells(today: string, byDay: TrainingStats['by_day']): WeekCell[] {
  const current = parseDay(today)
  const sinceMonday = (current.getUTCDay() + 6) % 7
  return WEEK_LETTERS.map((letter, index) => {
    const moment = new Date(current)
    moment.setUTCDate(current.getUTCDate() - sinceMonday + index)
    const date = isoDay(moment)
    return {
      date,
      letter,
      weekday: WEEKDAY_NAMES[index],
      trained: byDay.some((day) => day.date === date && day.reviewed > 0),
      today: date === today,
      future: date > today,
    }
  })
}

export function weekCellText(cell: WeekCell): string {
  const state = cell.future ? 'ainda não chegou' : cell.trained ? 'treinou' : 'não treinou'
  return `${cell.weekday}${cell.today ? ' (hoje)' : ''}: ${state}`
}
