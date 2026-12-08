import type { Color, TimeClass } from '../api/types'

export type Period = 'all' | '30' | '90' | '365'

export interface FilterValues {
  color: Color | ''
  period: Period
  timeClass: TimeClass | ''
}

export const NO_FILTERS: FilterValues = { color: '', period: 'all', timeClass: '' }

export const TIME_CLASSES: { value: TimeClass; label: string }[] = [
  { value: 'bullet', label: 'Bullet' },
  { value: 'blitz', label: 'Blitz' },
  { value: 'rapid', label: 'Rápida' },
  { value: 'daily', label: 'Diária' },
]

interface FiltersProps {
  values: FilterValues
  onChange: (values: FilterValues) => void
}

export function Filters({ values, onChange }: FiltersProps) {
  return (
    <div className="filters" role="group" aria-label="Filtros">
      <label className="field">
        Cor
        <select
          value={values.color}
          onChange={(e) => onChange({ ...values, color: e.target.value as FilterValues['color'] })}
        >
          <option value="">As duas</option>
          <option value="white">Brancas</option>
          <option value="black">Pretas</option>
        </select>
      </label>

      <label className="field">
        Período
        <select
          value={values.period}
          onChange={(e) => onChange({ ...values, period: e.target.value as Period })}
        >
          <option value="all">Todo o histórico</option>
          <option value="30">Últimos 30 dias</option>
          <option value="90">Últimos 90 dias</option>
          <option value="365">Últimos 365 dias</option>
        </select>
      </label>

      <label className="field">
        Controle de tempo
        <select
          value={values.timeClass}
          onChange={(e) =>
            onChange({ ...values, timeClass: e.target.value as FilterValues['timeClass'] })
          }
        >
          <option value="">Todos</option>
          {TIME_CLASSES.map(({ value, label }) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
      </label>
    </div>
  )
}

/** Primeiro dia do período em AAAA-MM-DD (UTC), contando hoje. */
export function periodStart(period: Period, today = new Date()): string | undefined {
  if (period === 'all') return undefined
  const start = new Date(today)
  start.setUTCDate(start.getUTCDate() - (Number(period) - 1))
  return start.toISOString().slice(0, 10)
}
