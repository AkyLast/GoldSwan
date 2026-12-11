import { Link } from 'react-router'
import { getPuzzles, getTrainingQueue, getTrainingStats } from '../../api/client'
import type { Generation, TrainingQueue } from '../../api/types'
import { formatCount, formatNumber } from '../../format'
import { useResource } from '../../hooks/useResource'
import { isGenerating, useTrainingData, type RefreshStatus } from '../../hooks/useTrainingData'
import { trainingLink } from '../../training'
import { Card } from '../Card'
import { Loading } from '../Loading'
import { RequestError } from '../openings/shared'
import { NoAnalysis, NoPuzzlesNotice, PuzzleRow, TrainingNotices } from './shared'

interface TodayViewProps {
  enabled: boolean
  today: string
  /** Endereço de um puzzle, mantendo o resto da URL. */
  puzzleHref: (id: number) => string
}

export function TodayView({ enabled, today, puzzleHref }: TodayViewProps) {
  const queue = useTrainingData(enabled, `queue:${today}`, () => getTrainingQueue({ today }))
  const data = queue.data
  const stats = useResource(enabled, `streak:${today}`, () => getTrainingStats({ days: 30, today }))

  if (queue.error) {
    return <RequestError title="Não foi possível carregar o treino de hoje" error={queue.error} onRetry={queue.reload} />
  }
  if (!data) return <Loading label="Carregando o treino de hoje…" variant="list" />

  const { counts, items, generation } = data
  return (
    <>
      <TrainingNotices generation={generation} status={queue.status} />
      {generation.total === 0 ? (
        <NoAnalysis />
      ) : (
        <Card title="Treino de hoje">
          <dl className="train-counts train-counts-big">
            <div>
              <dt>Para rever</dt>
              <dd>{formatNumber(counts.due)}</dd>
            </div>
            <div>
              <dt>Novos para hoje</dt>
              <dd>{formatNumber(counts.new_available)}</dd>
            </div>
            <div>
              <dt>Novos já feitos</dt>
              <dd>
                {formatNumber(Math.min(counts.new_today, counts.new_per_day))} de{' '}
                {formatNumber(counts.new_per_day)}
                {counts.new_today > counts.new_per_day &&
                  ` (+${formatNumber(counts.new_today - counts.new_per_day)} fora da fila)`}
              </dd>
            </div>
          </dl>
          <progress
            className="sync-progress"
            aria-label="Novos de hoje"
            max={Math.max(counts.new_per_day, 1)}
            value={Math.min(counts.new_today, counts.new_per_day)}
          />
          {stats.data && (
            <p className="support">
              {stats.data.streak_days > 0
                ? `Sequência: ${formatCount(stats.data.streak_days, 'dia seguido', 'dias seguidos')}.`
                : 'Sequência: resolva um puzzle hoje para começar uma.'}
            </p>
          )}

          {items.length === 0 ? (
            <EmptyQueue generation={generation} counts={counts} today={today} status={queue.status} />
          ) : (
            <>
              <Link className="button" to={puzzleHref(items[0].id)}>
                Começar o treino
              </Link>
              <ul className="puzzle-list" aria-label="Fila de hoje">
                {items.map((item) => (
                  <PuzzleRow
                    key={item.id}
                    item={item}
                    today={today}
                    href={puzzleHref(item.id)}
                    action={item.progress ? 'Rever' : 'Resolver'}
                  />
                ))}
              </ul>
              {counts.due + counts.new_available > items.length && (
                <p className="support">
                  Mostrando os {items.length} primeiros; os outros entram na fila conforme você resolve.
                </p>
              )}
            </>
          )}
          <Link className="text-link" to={trainingLink({ view: 'map' })}>
            Abrir o mapa de treino
          </Link>
        </Card>
      )}
    </>
  )
}

/** Fila vazia: cada motivo tem o seu texto, sem prometer o que não vai acontecer. */
function EmptyQueue({
  generation,
  counts,
  today,
  status,
}: {
  generation: Generation
  counts: TrainingQueue['counts']
  today: string
  status: RefreshStatus
}) {
  const quotaUsed = counts.new_today >= counts.new_per_day
  const generating = isGenerating(generation)
  const failed = generation.state === 'failed'
  // Só vale perguntar quantos puzzles existem quando está tudo gerado e nada apareceu para hoje.
  const checkTotal = !failed && !generating && !quotaUsed
  const all = useResource(checkTotal, `total:${today}`, () => getPuzzles({ limit: 1, today }))

  if (quotaUsed && counts.due === 0) {
    return (
      <p className="empty">
        Você já fez os novos de hoje. Volte amanhã, ou escolha uma trilha no mapa de treino.
      </p>
    )
  }
  if (failed) return <p className="empty">Ainda não há puzzles para treinar.</p>
  if (generating) {
    return (
      <p className="empty">
        Ainda não há puzzles prontos para hoje.
        {status.live && ' Eles aparecem aqui assim que ficarem prontos.'}
      </p>
    )
  }
  if (all.error) return <p className="empty">Nada para treinar agora.</p>
  if (!all.data) return <p className="empty">Conferindo os puzzles…</p>
  if (all.data.total === 0) return <NoPuzzlesNotice plain />
  return (
    <p className="empty">
      Nada para treinar agora. Volte amanhã, ou escolha uma trilha no mapa de treino.
    </p>
  )
}
