import { Link } from 'react-router'
import { getRanking } from '../../api/client'
import type { Color, PeriodFilters } from '../../api/types'
import { COLOR_NAME } from '../../chess'
import { LOW_SCORE, formatNumber } from '../../format'
import { useLiveResource } from '../../hooks/useLiveResource'
import { lineNotation, openingsLink } from '../../openingParams'
import { Card } from '../Card'
import { Notice } from '../Notice'
import { Loading } from '../Loading'
import { ScoreBar } from '../OpeningsTable'
import { RequestError, resultsText, useObserveIndex, type IndexProps } from './shared'

const RANKING_LIMIT = 50

interface RankingProps extends IndexProps {
  color: Color
  filters: PeriodFilters
}

export function Ranking({ color, filters, version, observe }: RankingProps) {
  const query = { color, ...filters, limit: RANKING_LIMIT }
  const ranking = useLiveResource(true, JSON.stringify(query), version, () => getRanking(query))
  useObserveIndex(ranking.data, observe)
  const data = ranking.data

  if (ranking.error) {
    return (
      <RequestError
        title="Não foi possível carregar as aberturas"
        error={ranking.error}
        onRetry={ranking.reload}
      />
    )
  }
  if (!data) return <Loading label="Carregando aberturas…" variant="table" />

  if (data.openings.length === 0) {
    const filtered = Object.keys(filters).length > 0
    return (
      <Notice
        title={
          data.index.state === 'running'
            ? 'Ainda não há partidas prontas para esta cor'
            : filtered
              ? 'Nenhuma partida com esses filtros'
              : `Nenhuma partida de ${COLOR_NAME[color]} ainda`
        }
      >
        {!filtered && data.index.state !== 'running' && (
          <p>
            Sincronize as partidas no <Link to="/">Painel</Link>, ou explore a teoria pela árvore.
          </p>
        )}
      </Notice>
    )
  }

  return (
    <Card title={`Suas aberturas de ${COLOR_NAME[color]}`}>
      <div className="table-scroll" role="region" aria-label="Ranking de aberturas" tabIndex={0}>
        <table className="data-table ranking-table">
          <thead>
            <tr>
              <th scope="col">Abertura</th>
              <th scope="col">Partidas</th>
              <th scope="col">Aproveitamento</th>
            </tr>
          </thead>
          <tbody>
            {data.openings.map((opening) => (
              <tr key={opening.family}>
                <th scope="row">
                  <Link
                    className="cell-link"
                    to={openingsLink({
                      color,
                      filters,
                      line: opening.line.map((move) => move.uci),
                    })}
                  >
                    {opening.family}
                  </Link>
                  <span className="support ranking-line">
                    {opening.eco && `${opening.eco} · `}
                    {lineNotation(opening.line)}
                  </span>
                </th>
                <td>
                  <span className="cell-count">{formatNumber(opening.games)}</span>
                  <span className="visually-hidden">{resultsText(opening)}</span>
                  {/* Em tela estreita cada resultado ocupa uma linha, sem quebrar no meio. */}
                  <span className="support record" aria-hidden="true">
                    <span>{opening.wins} V</span>
                    <span className="sep"> · </span>
                    <span>{opening.draws} E</span>
                    <span className="sep"> · </span>
                    <span>{opening.losses} D</span>
                  </span>
                </td>
                <td>
                  <ScoreBar
                    score={opening.score * 100}
                    tone={opening.score < LOW_SCORE ? 'danger' : 'success'}
                  />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {data.openings.length === RANKING_LIMIT && (
        <p className="support">Mostrando as {RANKING_LIMIT} famílias mais jogadas.</p>
      )}
    </Card>
  )
}
