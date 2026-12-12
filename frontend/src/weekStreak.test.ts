import { describe, expect, it } from 'vitest'
import { weekCells } from './weekStreak'

describe('weekCells', () => {
  it('a semana começa na segunda: domingo mostra a semana que termina nele', () => {
    const cells = weekCells('2026-12-13', [])
    expect(cells.map((cell) => cell.date)).toEqual(['2026-12-07', '2026-12-08', '2026-12-09', '2026-12-10', '2026-12-11', '2026-12-12', '2026-12-13'])
    expect(cells.at(-1)?.today).toBe(true)
    expect(cells.some((cell) => cell.future)).toBe(false)
  })

  it('segunda-feira abre uma semana nova, com o resto no futuro', () => {
    const cells = weekCells('2026-12-14', [{ date: '2026-12-13', reviewed: 3, correct: 2 }])
    expect(cells[0]).toMatchObject({ date: '2026-12-14', today: true, trained: false })
    expect(cells.slice(1).every((cell) => cell.future)).toBe(true)
    expect(cells.some((cell) => cell.trained)).toBe(false)
  })

  it('atravessa a virada do mês e do ano', () => {
    expect(weekCells('2027-01-01', []).map((cell) => cell.date)).toEqual([
      '2026-12-28', '2026-12-29', '2026-12-30', '2026-12-31', '2027-01-01', '2027-01-02', '2027-01-03',
    ])
  })

  it('só conta como treinado o dia com revisões', () => {
    const cells = weekCells('2026-12-09', [
      { date: '2026-12-07', reviewed: 0, correct: 0 },
      { date: '2026-12-08', reviewed: 1, correct: 0 },
    ])
    expect(cells.map((cell) => cell.trained).slice(0, 3)).toEqual([false, true, false])
  })
})
