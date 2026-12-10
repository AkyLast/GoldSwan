import { Link } from 'react-router'
import { getPositionGames } from '../../api/client'
import type { Color, MoveRef, PeriodFilters, PositionGame } from '../../api/types'
import { RESULT_LABEL, TIME_CLASS_LABEL } from '../../chess'
import { formatCount, formatDateTime } from '../../format'
import { useLiveResource } from '../../hooks/useLiveResource'
import { plyNotation } from '../../openingParams'
import { Loading } from '../Loading'
import {
  OPENINGS_PAGE_SIZE,
  Pagination,
  RequestError,
  useObserveIndex,
  type IndexProps,
} from './shared'

interface PositionGamesProps extends IndexProps {
  color: Color
  filters: PeriodFilters
  line: string
  ply: number
  /** Filtro: só as que seguiram com este lance. */
  move: MoveRef | undefined
  options: MoveRef[]
  page: number
  onMove: (uci: string) => void
  onPage: (page: number, replace?: boolean) => void
}

export function PositionGames(props: PositionGamesProps) {
  const { color, filters, line, ply, move, options, page, version, observe } = props
  const query = {
    color,
    ...filters,
    ...(line && { line }),
    ...(move && { move: move.uci }),
    limit: OPENINGS_PAGE_SIZE,
    offset: (page - 1) * OPENINGS_PAGE_SIZE,
  }
  const resource = useLiveResource(true, JSON.stringify(query), version, () =>
    getPositionGames(query),
  )
  useObserveIndex(resource.data, observe)
  const data = resource.data
  const pages = data ? Math.max(1, Math.ceil(data.total / OPENINGS_PAGE_SIZE)) : 1

  return (
    <section id="partidas-da-posicao" className="card" aria-labelledby="titulo-partidas">
      <h2 id="titulo-partidas">Partidas desta posição</h2>
      <label className="field">
        Lance seguinte
        <select value={move?.uci ?? ''} onChange={(e) => props.onMove(e.target.value)}>
          <option value="">Todos</option>
          {options.map((option) => (
            <option key={option.uci} value={option.uci}>
              {plyNotation(ply, option.san)}
            </option>
          ))}
        </select>
      </label>

      {resource.error ? (
        <RequestError
          title="Não foi possível carregar as partidas"
          error={resource.error}
          onRetry={resource.reload}
        />
      ) : !data ? (
        <Loading label="Carregando partidas…" variant="list" />
      ) : data.total === 0 ? (
        <p className="empty">Nenhuma partida passou por aqui com essas escolhas.</p>
      ) : (
        <>
          <p className="muted" role="status">
            {formatCount(data.total, 'partida', 'partidas')}
          </p>
          <ul className="game-list" aria-label="Partidas desta posição">
            {data.games.map((game) => (
              <Row key={game.id} game={game} />
            ))}
          </ul>
          <Pagination page={page} pages={pages} onPage={props.onPage} label="Páginas das partidas" />
        </>
      )}
    </section>
  )
}

function Row({ game }: { game: PositionGame }) {
  // Sem lance seguinte, `ply` aponta para depois do último: o link usa o anterior.
  const target = game.move ? game.ply : game.ply - 1
  const exit = game.theory_exit
  return (
    <li>
      <Link className="game-row" to={`/partidas/${game.id}?ply=${target}`}>
        <span className={`result result-${game.result}`}>{RESULT_LABEL[game.result]}</span>
        <span className="game-main">
          <span className="game-opponent">
            {game.opponent}
            {game.opponent_rating !== null && ` (${game.opponent_rating})`}
          </span>
          <span className="support">
            {formatDateTime(game.end_time)} · {TIME_CLASS_LABEL[game.time_class]}
          </span>
          <span className="support">{game.opening_name}</span>
          <span className="support">
            {exit
              ? `Saída da base: ${plyNotation(exit.ply, exit.san)} (${exit.by_user ? 'sua' : 'do adversário'})`
              : 'Terminou ainda na base'}
          </span>
        </span>
        <span className="game-analysis">
          {game.move ? `Seguiu ${plyNotation(game.ply, game.move.san)}` : 'Terminou aqui'}
        </span>
      </Link>
    </li>
  )
}
