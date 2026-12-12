import { Link } from 'react-router'
import { getRanking } from '../../api/client'
import type { Color, PeriodFilters, RankedRepertoire } from '../../api/types'
import { COLOR_NAME } from '../../chess'
import { LOW_SCORE, formatCount } from '../../format'
import { useLiveResource } from '../../hooks/useLiveResource'
import { lineNotation, openingsLink } from '../../openingParams'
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
      <MiniBoardSprite />
      <ul className="opening-cards" aria-label="Ranking de aberturas">
        {data.openings.map((opening) => {
          const ucis = opening.line.map((move) => move.uci)
          return (
            <li key={opening.family} className="opening-card">
              <div className="opening-mini">
                <MiniBoard
                  fen={opening.fen}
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
                {opening.repertoire && <RepertoireProgress games={opening.games} repertoire={opening.repertoire} />}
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

/** Por PARTIDA da família: seguiu as marcas, saiu delas ou nunca chegou a uma posição marcada. */
function RepertoireProgress({ games, repertoire }: { games: number; repertoire: RankedRepertoire }) {
  const { followed, deviated, not_reached: notReached } = repertoire
  const share = (value: number) => (games === 0 ? 0 : (value / games) * 100)
  // Com marcas na cor mas nenhuma partida chegando a elas, "seguido em 0 de N" leria como "você nunca segue o repertório".
  if (followed + deviated === 0) {
    return (
      <div className="opening-repertoire">
        <span className="support">
          {games === 1
            ? 'A partida não chegou às posições marcadas'
            : `Nenhuma das ${formatCount(games, 'partida', 'partidas')} chegou às posições marcadas`}
        </span>
      </div>
    )
  }
  const spoken = `Repertório seguido em ${followed} de ${formatCount(games, 'partida', 'partidas')}. Saiu dele em ${deviated}. Não chegou a uma posição marcada em ${notReached}.`
  return (
    <div className="opening-repertoire">
      <span className="support" aria-hidden="true">
        Repertório: seguido em {followed.toLocaleString('pt-BR')} de {formatCount(games, 'partida', 'partidas')}
      </span>
      <span className="rep-track" aria-hidden="true">
        <span className="rep-followed" style={{ width: `${share(followed)}%` }} />
        <span className="rep-deviated" style={{ width: `${share(deviated)}%` }} />
        <span className="rep-not-reached" style={{ width: `${share(notReached)}%` }} />
      </span>
      <span className="support rep-numbers" aria-hidden="true">
        {followed.toLocaleString('pt-BR')} seguiu · {deviated.toLocaleString('pt-BR')} saiu · {notReached.toLocaleString('pt-BR')} não chegou
      </span>
      <span className="visually-hidden">{spoken}</span>
    </div>
  )
}
