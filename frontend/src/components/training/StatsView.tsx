import { getTrainingStats } from '../../api/client'
import type { TrainingStats } from '../../api/types'
import { formatCount, formatNumber } from '../../format'
import { useTrainingData } from '../../hooks/useTrainingData'
import { DAY_OPTIONS, THEME_LABEL, formatDay } from '../../training'
import { Card } from '../Card'
import { Loading } from '../Loading'
import { RequestError } from '../openings/shared'
import { NoAnalysis, TrainingNotices } from './shared'

const percent = (value: number | null) =>
  value === null ? '—' : `${Math.round(value * 100).toLocaleString('pt-BR')}%`

export function StatsView({
  enabled,
  today,
  days,
  onDays,
}: {
  enabled: boolean
  today: string
  days: number
  onDays: (days: number) => void
}) {
  const stats = useTrainingData(enabled, `stats:${days}:${today}`, () => getTrainingStats({ days, today }))
  const data = stats.data

  if (stats.error) {
    return <RequestError title="Não foi possível carregar as estatísticas" error={stats.error} onRetry={stats.reload} />
  }
  if (!data) return <Loading label="Carregando as estatísticas…" variant="cards" />

  return (
    <>
      <TrainingNotices generation={data.generation} status={stats.status} />
      {data.generation.total === 0 ? (
        <NoAnalysis />
      ) : (
        <Card title="Seu treino">
          <label className="field">
            Período
            <select value={days} onChange={(e) => onDays(Number(e.target.value))}>
              {DAY_OPTIONS.map((option) => (
                <option key={option} value={option}>
                  Últimos {option} dias
                </option>
              ))}
            </select>
          </label>

          <dl className="train-counts">
            <div>
              <dt>Puzzles treinados</dt>
              <dd>{formatNumber(data.reviewed)}</dd>
            </div>
            <div>
              <dt>Acertos de primeira</dt>
              <dd>{formatNumber(data.correct)}</dd>
            </div>
            <div>
              <dt>Aproveitamento</dt>
              <dd>{percent(data.accuracy)}</dd>
            </div>
            <div>
              <dt>Dias seguidos</dt>
              <dd>{formatNumber(data.streak_days)}</dd>
            </div>
          </dl>

          {data.reviewed === 0 ? (
            <p className="empty">Você ainda não treinou neste período. Os números aparecem depois do primeiro puzzle.</p>
          ) : (
            <>
              <DayBars days={data.by_day} />
              <details>
                <summary>Ver dia a dia</summary>
                <div className="table-scroll" role="region" aria-label="Treino por dia" tabIndex={0}>
                  <table className="data-table stats-table">
                    <thead>
                      <tr>
                        <th scope="col">Dia</th>
                        <th scope="col">Treinados</th>
                        <th scope="col">Acertos</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.by_day
                        .filter((day) => day.reviewed > 0)
                        .map((day) => (
                          <tr key={day.date}>
                            <th scope="row">{formatDay(day.date)}</th>
                            <td>{day.reviewed}</td>
                            <td>{day.correct}</td>
                          </tr>
                        ))}
                    </tbody>
                  </table>
                </div>
              </details>
              <ThemeTable rows={data.by_theme} />
            </>
          )}
        </Card>
      )}
    </>
  )
}

/** Barras por dia: o total e a parte certa. A tabela "Ver dia a dia" é a versão para leitor de tela. */
function DayBars({ days }: { days: TrainingStats['by_day'] }) {
  const most = Math.max(1, ...days.map((day) => day.reviewed))
  const total = days.reduce((sum, day) => sum + day.reviewed, 0)
  const active = days.filter((day) => day.reviewed > 0).length
  return (
    <div className="day-chart">
      <div
        className="day-bars"
        role="img"
        aria-label={`${formatCount(total, 'puzzle treinado', 'puzzles treinados')} em ${formatCount(active, 'dia', 'dias')} de ${days.length}`}
      >
        {days.map((day) => (
          <span key={day.date} className="day-bar" title={`${formatDay(day.date)}: ${day.correct} de ${day.reviewed}`}>
            <span className="day-bar-total" style={{ height: `${(day.reviewed / most) * 100}%` }}>
              <span
                className="day-bar-correct"
                style={{ height: day.reviewed ? `${(day.correct / day.reviewed) * 100}%` : 0 }}
              />
            </span>
          </span>
        ))}
      </div>
      <div className="day-axis" aria-hidden="true">
        <span>{formatDay(days[0].date)}</span>
        <span>Dia com mais treino: {most}</span>
        <span>{formatDay(days[days.length - 1].date)}</span>
      </div>
      <ul className="day-legend" aria-hidden="true">
        <li>
          <span className="day-swatch day-swatch-correct" /> Acertos de primeira
        </li>
        <li>
          <span className="day-swatch" /> Treinados no dia
        </li>
      </ul>
    </div>
  )
}

function ThemeTable({ rows }: { rows: TrainingStats['by_theme'] }) {
  if (rows.length === 0) return null
  return (
    <div className="table-scroll" role="region" aria-label="Treino por tipo" tabIndex={0}>
      <table className="data-table stats-table">
        <thead>
          <tr>
            <th scope="col">Tipo</th>
            <th scope="col">Acertos</th>
            <th scope="col">Aproveitamento</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.theme}>
              <th scope="row">{THEME_LABEL[row.theme]}</th>
              <td>
                {row.correct} de {row.reviewed}
              </td>
              <td>{percent(row.accuracy)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
