import { Link } from 'react-router'
import { getRanking, getRepertoire } from '../../api/client'
import type { Color, PeriodFilters } from '../../api/types'
import { COLOR_NAME } from '../../chess'
import { LOW_SCORE, formatCount } from '../../format'
import { useLiveResource } from '../../hooks/useLiveResource'
import { lineNotation, openingsLink, repertoireMarksOnLine } from '../../openingParams'
import { replay, START_FEN } from '../../play/rules'
import { Card } from '../Card'
import { Notice } from '../Notice'
import { Loading } from '../Loading'
import { ScoreBar } from '../OpeningsTable'
import { MiniBoard, MiniBoardSprite } from './MiniBoard'
import { RequestError, ResultBar, useObserveIndex, type IndexProps } from './shared'

const RANKING_LIMIT = 50

interface RankingProps extends IndexProps {
  color: Color
  filters: PeriodFilters
}

export function Ranking({ color, filters, version, observe }: RankingProps) {
  const query = { color, ...filters, limit: RANKING_LIMIT }
  const ranking = useLiveResource(true, JSON.stringify(query), version, () => getRanking(query))
  useObserveIndex(ranking.data, observe)
  const repertoire = useLiveResource(true, `ranking-repertoire:${color}`, version, () => getRepertoire(color))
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

  const entries = repertoire.data?.entries ?? null
  return (
    <Card title={`Suas aberturas de ${COLOR_NAME[color]}`}>
      <MiniBoardSprite />
      <ul className="opening-cards" aria-label="Ranking de aberturas">
        {data.openings.map((opening) => {
          const ucis = opening.line.map((move) => move.uci)
          return (
            <li key={opening.family} className="opening-card">
              <div className="opening-mini">
                <MiniBoard
                  fen={replay(START_FEN, ucis).fen}
                  orientation={color}
                  label={`Posição da linha principal de ${opening.family}`}
                />
              </div>
              <div className="opening-body">
                <Link className="opening-name" to={openingsLink({ color, filters, line: ucis })}>
                  {opening.family}
                </Link>
                <span className="support ranking-line">
                  {opening.eco && `${opening.eco} · `}
                  {lineNotation(opening.line)}
                </span>
                <div className="opening-games">
                  <span className="cell-count">{formatCount(opening.games, 'partida', 'partidas')}</span>
                  <ResultBar wins={opening.wins} draws={opening.draws} losses={opening.losses} />
                </div>
                <div className="opening-score">
                  <span className="support">Aproveitamento</span>
                  <ScoreBar score={opening.score * 100} tone={opening.score < LOW_SCORE ? 'danger' : 'success'} />
                </div>
                {entries && <RepertoireNote marks={repertoireMarksOnLine(ucis, entries)} />}
              </div>
            </li>
          )
        })}
      </ul>
      {data.openings.length === RANKING_LIMIT && (
        <p className="support">Mostrando as {RANKING_LIMIT} famílias mais jogadas.</p>
      )}
    </Card>
  )
}

function RepertoireNote({ marks }: { marks: number }) {
  if (marks === 0) return null
  return <p className="support opening-repertoire">{formatCount(marks, 'lance marcado', 'lances marcados')} nesta linha ou a partir dela</p>
}
