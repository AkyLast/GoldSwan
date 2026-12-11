import { Link } from 'react-router'
import { getTrainingMap } from '../../api/client'
import type { Phase, PuzzleTheme, Trail } from '../../api/types'
import { formatCount, formatNumber } from '../../format'
import { useOverflowX } from '../../hooks/useOverflowX'
import { isGenerating, useTrainingData } from '../../hooks/useTrainingData'
import { PHASES, PHASE_LABEL, THEMES, THEME_HINT, THEME_ICON, THEME_LABEL, trainingLink } from '../../training'
import { Icon } from '../Icon'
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
                    <Icon name={THEME_ICON[trail.theme]} size={18} className="worst-icon" />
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

            <TrailMatrix trails={trails} />
          </Card>
        </>
      )}
    </>
  )
}

const cellName = (trail: Trail) =>
  [
    `${trailName(trail)}: ${formatCount(trail.errors, 'erro', 'erros')}`,
    `${trail.solved} de ${trail.total} resolvidos`,
    `${Math.min(trail.unlocked, trail.total)} liberados`,
    ...(trail.due > 0 ? [`${trail.due} para rever`] : []),
  ].join(', ')

function TrailMatrix({ trails }: { trails: Trail[] }) {
  const most = Math.max(1, ...trails.map((trail) => trail.errors))
  const find = (phase: Phase, theme: PuzzleTheme) =>
    trails.find((trail) => trail.phase === phase && trail.theme === theme)
  const themes = THEMES.filter((theme) => trails.some((trail) => trail.theme === theme))
  const { ref, overflowing } = useOverflowX<HTMLDivElement>()
  return (
    <>
      <div
        ref={ref}
        className="matrix-wrap"
        role="region"
        aria-label="Mapa por fase e tipo de erro"
        tabIndex={overflowing ? 0 : undefined}
      >
        <table className="matrix">
          <caption className="visually-hidden">
            Erros que viraram puzzle, por fase da partida e tipo de erro. Escolha uma célula para abrir a trilha.
          </caption>
          <thead>
            <tr>
              <td />
              {themes.map((theme) => (
                <th key={theme} scope="col" title={THEME_HINT[theme]}>
                  <Icon name={THEME_ICON[theme]} size={20} />
                  <span>{THEME_LABEL[theme]}</span>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {PHASES.map((phase) => (
              <tr key={phase}>
                <th scope="row">{PHASE_LABEL[phase]}</th>
                {themes.map((theme) => {
                  const trail = find(phase, theme)
                  if (!trail) {
                    return (
                      <td key={theme} className="matrix-empty">
                        <span aria-hidden="true">—</span>
                        <span className="visually-hidden">Sem erros</span>
                      </td>
                    )
                  }
                  const level = Math.round(10 + (trail.errors / most) * 50)
                  return (
                    <td key={theme} className="matrix-cell" style={{ ['--level' as string]: `${level}%` }}>
                      <Link
                        to={trailHref(trail)}
                        aria-label={cellName(trail)}
                      >
                        <span className="matrix-errors">{trail.errors}</span>
                        <span className="matrix-solved">
                          {trail.solved}/{trail.total}
                        </span>
                      </Link>
                    </td>
                  )
                })}
              </tr>
            ))}
          </tbody>
        </table>
        <p className="support">Cada célula mostra quantos erros viraram puzzle e quantos já foram resolvidos; quanto mais escura, mais erros.</p>
      </div>
      {overflowing && <p className="support matrix-hint">Role a tabela para o lado para ver todos os tipos de erro.</p>}
    </>
  )
}
