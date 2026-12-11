import { Link } from 'react-router'
import { getGames, getTips, getTrainingQueue, getTrainingStats } from '../api/client'
import { PRIORITY_LABEL } from '../tips'
import { useResource } from '../hooks/useResource'
import { firstSentence, minutesText, planItems, streakDots, STREAK_DAYS_WINDOW, topTip } from '../today'
import { formatDay, localToday } from '../training'
import { Card } from './Card'
import { Loading } from './Loading'

const WEEKDAY = ['dom', 'seg', 'ter', 'qua', 'qui', 'sex', 'sáb']

function weekday(day: string): string {
  const [y, m, d] = day.split('-').map(Number)
  return WEEKDAY[new Date(y, m - 1, d).getDay()]
}

function DicasLink() {
  return (
    <Link className="text-link" to="/dicas">
      Ver as dicas do treinador
    </Link>
  )
}

function Unavailable({ what, onRetry }: { what: string; onRetry: () => void }) {
  return (
    <>
      <p className="muted">{`Não foi possível carregar ${what}.`}</p>
      <button type="button" className="button button-secondary" aria-label={`Tentar de novo: ${what}`} onClick={onRetry}>
        Tentar de novo
      </button>
    </>
  )
}

export function TodayCards({ enabled, refreshKey }: { enabled: boolean; refreshKey: string }) {
  const today = localToday()
  const tips = useResource(enabled, `today-tips:${refreshKey}`, () => getTips())
  const queue = useResource(enabled, `today-queue:${today}:${refreshKey}`, () => getTrainingQueue({ today, limit: 1 }))
  const stats = useResource(enabled, `today-stats:${today}:${refreshKey}`, () => getTrainingStats({ days: STREAK_DAYS_WINDOW, today }))
  const last = useResource(enabled, `today-last:${refreshKey}`, () => getGames({ analyzed: true, limit: 1 }))

  return (
    <div className="today-grid">
      <TipCard state={tips} />
      <PlanCard queue={queue} last={last} />
      <StreakCard state={stats} />
    </div>
  )
}

function TipCard({ state }: { state: ReturnType<typeof useResource<Awaited<ReturnType<typeof getTips>>>> }) {
  const tip = state.data ? topTip(state.data.tips) : null
  return (
    <Card title="Dica do treinador">
      {state.loading && !state.data && <Loading label="Carregando a dica…" />}
      {state.error && (
        <>
          <Unavailable what="a dica" onRetry={state.reload} />
          <DicasLink />
        </>
      )}
      {state.data && !state.error && tip && (
        <>
          <p className="today-tip-title">
            <strong>{tip.title}</strong> <span className={`badge priority-${tip.priority}`}>{PRIORITY_LABEL[tip.priority]}</span>
          </p>
          <p>{firstSentence(tip.explanation)}</p>
          <DicasLink />
        </>
      )}
      {state.data && !state.error && !tip && (
        <>
          <p className="muted">
            {state.data.tips.length > 0
              ? 'Você dispensou todas as dicas deste lote.'
              : 'Ainda não há dicas geradas.'}
          </p>
          <DicasLink />
        </>
      )}
    </Card>
  )
}

function PlanCard({
  queue,
  last,
}: {
  queue: ReturnType<typeof useResource<Awaited<ReturnType<typeof getTrainingQueue>>>>
  last: ReturnType<typeof useResource<Awaited<ReturnType<typeof getGames>>>>
}) {
  const lastId = last.data?.games[0]?.id ?? null
  const items = planItems(queue.data?.counts ?? null, lastId)
  const loading = (queue.loading && !queue.data) || (last.loading && !last.data)
  const total = items.reduce((sum, item) => sum + item.minutes, 0)
  return (
    <Card title="Plano de hoje">
      {loading && <Loading label="Carregando o plano de hoje…" />}
      {!loading && items.length > 0 && (
        <>
          <ul className="today-plan">
            {items.map((item) => (
              <li key={item.key}>
                <Link className="text-link" to={item.to}>
                  {item.text}
                </Link>
                <span className="support">{minutesText(item.minutes)}</span>
              </li>
            ))}
          </ul>
          {!queue.error && <p className="support">{`Total: ${minutesText(total)}. Os minutos são uma estimativa.`}</p>}
        </>
      )}
      {!loading && queue.error && <Unavailable what="os puzzles de hoje" onRetry={queue.reload} />}
      {!loading && !queue.error && items.length === 0 && (
        <p className="muted">Nada pendente para hoje.</p>
      )}
    </Card>
  )
}

function StreakCard({ state }: { state: ReturnType<typeof useResource<Awaited<ReturnType<typeof getTrainingStats>>>> }) {
  const data = state.data
  const dots = data ? streakDots(data.by_day) : []
  return (
    <Card title="Sequência">
      {state.loading && !data && <Loading label="Carregando a sequência…" />}
      {state.error && <Unavailable what="a sequência" onRetry={state.reload} />}
      {data && !state.error && (
        <>
          <p className="today-streak">
            <strong>{data.streak_days}</strong> {data.streak_days === 1 ? 'dia seguido' : 'dias seguidos'}
          </p>
          <ol className="streak-dots" aria-label="Últimos 7 dias de treino">
            {dots.map((dot) => (
              <li
                key={dot.date}
                className={dot.trained ? 'streak-dot streak-dot-on' : 'streak-dot'}
                aria-label={`${formatDay(dot.date)}: ${dot.trained ? 'treinou' : 'sem treino'}`}
              >
                <span className="streak-dot-mark" aria-hidden="true" />
                <span className="support" aria-hidden="true">
                  {weekday(dot.date)}
                </span>
              </li>
            ))}
          </ol>
          {data.streak_days === 0 && (
            <p className="support">{`Resolva um puzzle hoje para começar uma sequência.`}</p>
          )}
        </>
      )}
    </Card>
  )
}
