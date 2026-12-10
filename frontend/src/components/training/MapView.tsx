import { Link } from 'react-router'
import { getTrainingMap } from '../../api/client'
import type { Trail } from '../../api/types'
import { formatCount, formatNumber } from '../../format'
import { isGenerating, useTrainingData } from '../../hooks/useTrainingData'
import { PHASES, PHASE_LABEL, THEME_HINT, THEME_LABEL, trainingLink } from '../../training'
import { Card } from '../Card'
import { Notice } from '../Notice'
import { Loading } from '../Loading'
import { RequestError } from '../openings/shared'
import { NoAnalysis, NoPuzzlesNotice, TrainingNotices } from './shared'

export const trailName = (trail: Pick<Trail, 'phase' | 'theme'>) =>
  `${THEME_LABEL[trail.theme]} · ${PHASE_LABEL[trail.phase]}`

const trailHref = (trail: Pick<Trail, 'phase' | 'theme'>) =>
  trainingLink({ view: 'map', trail: { phase: trail.phase, theme: trail.theme } })

export function MapView({ enabled, today }: { enabled: boolean; today: string }) {
  const map = useTrainingData(enabled, `map:${today}`, () => getTrainingMap(today))
  const data = map.data

  if (map.error) {
    return <RequestError title="Não foi possível carregar o mapa de treino" error={map.error} onRetry={map.reload} />
  }
  if (!data) return <Loading label="Carregando o mapa de treino…" variant="cards" />

  const { generation, totals, coverage, unlock, trails } = data
  const mostErrors = Math.max(1, ...trails.map((trail) => trail.errors))

  return (
    <>
      <TrainingNotices generation={generation} status={map.status} />
      {generation.total === 0 ? (
        <NoAnalysis />
      ) : trails.length === 0 ? (
        generation.state === 'failed' ? (
          <Notice title="Ainda não há puzzles">
            <p>A criação parou por erro; veja o aviso acima.</p>
          </Notice>
        ) : isGenerating(generation) ? (
          <Notice title="Ainda não há puzzles">
            <p>
              {map.status.live
                ? 'Eles estão sendo preparados e aparecem aqui sozinhos.'
                : 'Eles ainda não ficaram prontos.'}
            </p>
          </Notice>
        ) : (
          <NoPuzzlesNotice errors={coverage.errors} />
        )
      ) : (
        <>
          <Card title="Onde você mais erra">
            <p className="muted">
              Os erros graves que viraram puzzle, por tipo e fase da partida.{' '}
              {formatCount(coverage.puzzles, 'erro virou', 'erros viraram')} puzzle de{' '}
              {formatCount(coverage.errors, 'erro seu', 'erros seus')}
              {coverage.discarded > 0 &&
                `; ${formatCount(coverage.discarded, 'foi descartado', 'foram descartados')} por não ter um único lance melhor`}
              .
            </p>
            <ol className="worst-list" aria-label="Tipos de erro mais frequentes">
              {trails.slice(0, 5).map((trail) => (
                <li key={`${trail.phase}:${trail.theme}`}>
                  <Link className="worst-link" to={trailHref(trail)}>
                    {trailName(trail)}
                  </Link>
                  <span className="worst-bar" aria-hidden="true">
                    <span style={{ width: `${(trail.errors / mostErrors) * 100}%` }} />
                  </span>
                  <span className="support">
                    {formatCount(trail.errors, 'erro', 'erros')} · perda média {formatNumber(trail.avg_loss)}{' '}
                    pontos
                  </span>
                </li>
              ))}
            </ol>
          </Card>

          <Card title="Mapa de treino">
            <dl className="train-counts">
              <div>
                <dt>Puzzles</dt>
                <dd>{formatNumber(totals.puzzles)}</dd>
              </div>
              <div>
                <dt>Para rever</dt>
                <dd>{formatNumber(totals.due)}</dd>
              </div>
              <div>
                <dt>Novos</dt>
                <dd>{formatNumber(totals.new)}</dd>
              </div>
              <div>
                <dt>Aprendendo</dt>
                <dd>{formatNumber(totals.learning + totals.reviewing)}</dd>
              </div>
              <div>
                <dt>Dominados</dt>
                <dd>{formatNumber(totals.mastered)}</dd>
              </div>
            </dl>
            <p className="support">
              Cada trilha libera {unlock.initial} puzzles; a cada {unlock.per_solved} resolvidos, mais{' '}
              {unlock.step}. Dá para treinar qualquer puzzle, mesmo trancado.
            </p>

            {PHASES.map((phase) => {
              const group = trails.filter((trail) => trail.phase === phase)
              if (group.length === 0) return null
              return (
                <section key={phase} aria-labelledby={`fase-${phase}`}>
                  <h3 id={`fase-${phase}`} className="trail-phase">
                    {PHASE_LABEL[phase]}
                  </h3>
                  <ul className="trail-grid">
                    {group.map((trail) => (
                      <TrailCard key={trail.theme} trail={trail} />
                    ))}
                  </ul>
                </section>
              )
            })}
          </Card>
        </>
      )}
    </>
  )
}

function TrailCard({ trail }: { trail: Trail }) {
  return (
    <li className="trail-card">
      <Link className="trail-title" to={trailHref(trail)}>
        {THEME_LABEL[trail.theme]}
        <span className="visually-hidden"> no {PHASE_LABEL[trail.phase].toLowerCase()}</span>
      </Link>
      <p className="support">{THEME_HINT[trail.theme]}</p>
      <progress
        className="sync-progress"
        aria-label={`Resolvidos: ${trailName(trail)}`}
        max={trail.total || 1}
        value={trail.solved}
      />
      <p className="support">
        {trail.solved} de {trail.total} resolvidos · {Math.min(trail.unlocked, trail.total)} liberados
        {trail.due > 0 && ` · ${formatCount(trail.due, 'para rever', 'para rever')}`}
      </p>
    </li>
  )
}
