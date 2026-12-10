import { Link } from 'react-router'
import { getDeviations } from '../../api/client'
import type { Color, PeriodFilters } from '../../api/types'
import { RESULT_LABEL, TIME_CLASS_LABEL } from '../../chess'
import { formatCount, formatDateTime } from '../../format'
import { useLiveResource } from '../../hooks/useLiveResource'
import { lineNotation, openingsLink, plyNotation } from '../../openingParams'
import { Card } from '../Card'
import { Notice } from '../Notice'
import { Loading } from '../Loading'
import {
  OPENINGS_PAGE_SIZE,
  Pagination,
  RequestError,
  useObserveIndex,
  type IndexProps,
} from './shared'

interface DeviationsProps extends IndexProps {
  color: Color
  filters: PeriodFilters
  page: number
  onPage: (page: number, replace?: boolean) => void
}

export function Deviations({ color, filters, page, onPage, version, observe }: DeviationsProps) {
  const query = {
    color,
    ...filters,
    limit: OPENINGS_PAGE_SIZE,
    offset: (page - 1) * OPENINGS_PAGE_SIZE,
  }
  const resource = useLiveResource(true, JSON.stringify(query), version, () => getDeviations(query))
  useObserveIndex(resource.data, observe)
  const data = resource.data

  if (resource.error) {
    return (
      <RequestError
        title="Não foi possível carregar os desvios"
        error={resource.error}
        onRetry={resource.reload}
      />
    )
  }
  if (!data) return <Loading label="Carregando desvios…" variant="list" />

  if (data.marked_positions === 0) {
    return (
      <Notice title="Nenhum lance marcado no repertório">
        <p>
          Abra a <Link to={openingsLink({ color, filters, line: [] })}>árvore</Link> e marque os
          lances que você quer jogar. As partidas que fugirem deles aparecem aqui.
        </p>
      </Notice>
    )
  }

  const pages = Math.max(1, Math.ceil(data.total / OPENINGS_PAGE_SIZE))
  return (
    <Card title="Desvios do repertório">
      <p className="muted" role="status">
        {formatCount(data.marked_positions, 'posição marcada', 'posições marcadas')} ·{' '}
        {formatCount(data.games_reached, 'partida passou', 'partidas passaram')} por elas ·{' '}
        {formatCount(data.total, 'desvio', 'desvios')}
      </p>
      {data.total === 0 ? (
        <p className="empty">Nenhum desvio.</p>
      ) : (
        <ul className="tree-moves" aria-label="Desvios">
          {data.deviations.map(({ game, ply, line, played, expected }) => (
            <li key={game.id} className="tree-move">
              <p>
                <span className={`result result-${game.result}`}>{RESULT_LABEL[game.result]}</span>{' '}
                contra <strong>{game.opponent}</strong>
              </p>
              <p className="support">
                {formatDateTime(game.end_time)} · {TIME_CLASS_LABEL[game.time_class]}
              </p>
              <p>
                {line.length ? `Depois de ${lineNotation(line)}` : 'Na posição inicial'}, você jogou{' '}
                <strong>{plyNotation(ply, played.san)}</strong>. O repertório é{' '}
                <strong>{plyNotation(ply, expected.san)}</strong>.
              </p>
              <div className="tree-move-actions">
                <Link className="text-action" to={`/partidas/${game.id}?ply=${ply}`}>
                  Ver na partida
                  <span className="visually-hidden"> contra {game.opponent}</span>
                </Link>
                <Link
                  className="text-action"
                  to={openingsLink({ color, filters, line: line.map((m) => m.uci) })}
                >
                  Estudar a posição
                  <span className="visually-hidden"> do desvio contra {game.opponent}</span>
                </Link>
              </div>
            </li>
          ))}
        </ul>
      )}
      {data.total > 0 && (
        <Pagination page={page} pages={pages} onPage={onPage} label="Páginas dos desvios" />
      )}
    </Card>
  )
}
