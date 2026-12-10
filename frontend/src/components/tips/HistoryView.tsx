import { Link } from 'react-router'
import { getTipBatches } from '../../api/client'
import type { TimeClass } from '../../api/types'
import { formatCount, formatDateTime } from '../../format'
import { useLiveResource } from '../../hooks/useLiveResource'
import { timeClassLabel, tipsLink } from '../../tips'
import { Card } from '../Card'
import { Loading } from '../Loading'
import { RequestError } from '../openings/shared'

const LIMIT = 20

/** Um item por geração, do mais novo ao mais antigo. */
export function HistoryView({
  enabled,
  version,
  current,
  timeClass,
}: {
  enabled: boolean
  version: number
  current: number | null
  timeClass: TimeClass | null
}) {
  const list = useLiveResource(enabled, 'tip-batches', version, () => getTipBatches(LIMIT))
  if (list.error) {
    return <RequestError title="Não foi possível carregar o histórico" error={list.error} onRetry={list.reload} />
  }
  if (!list.data) return <Loading label="Carregando o histórico…" variant="list" />
  const { batches } = list.data

  return (
    <Card title="Histórico de gerações">
      {batches.length === 0 ? (
        <p className="empty">Nenhuma geração ainda.</p>
      ) : (
        <>
          <ul className="batch-list" aria-label="Lotes de dicas">
            {batches.map((batch, index) => {
              const selected = current === batch.id || (current === null && index === 0)
              return (
                <li key={batch.id} className="batch-row" aria-current={selected ? 'true' : undefined}>
                  <div className="batch-main">
                    <Link className="text-link" to={tipsLink({ batch: index === 0 ? null : batch.id, timeClass })}>
                      Lote {batch.id}
                      {index === 0 && ' (mais recente)'}
                    </Link>
                    <p className="support">
                      {formatDateTime(batch.created_at)} · {batch.model} ({batch.provider}) ·{' '}
                      {timeClassLabel(batch.time_class)} · prompt v{batch.prompt_version}
                    </p>
                  </div>
                  <p className="batch-counts">
                    {formatCount(batch.tips, 'dica', 'dicas')}
                    {batch.useful > 0 && ` · ${formatCount(batch.useful, 'útil', 'úteis')}`}
                    {batch.dismissed > 0 && ` · ${formatCount(batch.dismissed, 'dispensada', 'dispensadas')}`}
                  </p>
                </li>
              )
            })}
          </ul>
          {batches.length === LIMIT && <p className="support">Mostrando os {LIMIT} lotes mais recentes.</p>}
        </>
      )}
    </Card>
  )
}
