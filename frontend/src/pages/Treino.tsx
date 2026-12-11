import { Link, useNavigate, useSearchParams } from 'react-router'
import { HealthNotices } from '../components/HealthNotices'
import { useLayoutContext } from '../components/Layout'
import { Notice } from '../components/Notice'
import { PageHeader } from '../components/PageHeader'
import { MapView } from '../components/training/MapView'
import { PuzzlePage } from '../components/training/PuzzleSolver'
import { BackLink } from '../components/training/shared'
import { StatsView } from '../components/training/StatsView'
import { TodayView } from '../components/training/TodayView'
import { TrailView } from '../components/training/TrailView'
import {
  isPuzzleId,
  localToday,
  readTrainingParams,
  trainingLink,
  type TrainingView,
} from '../training'

const TABS: [TrainingView, string][] = [
  ['today', 'Hoje'],
  ['map', 'Mapa de treino'],
  ['stats', 'Estatísticas'],
]

export function Treino() {
  const { health } = useLayoutContext()
  const enabled = health.kind === 'ok' && Boolean(health.username)
  // A URL guarda a aba, a trilha, o filtro e o puzzle aberto: Voltar e recarregar funcionam.
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const { puzzle: puzzleParam, ...state } = readTrainingParams(params)
  const { view, trail } = state
  const today = localToday()
  const puzzleHref = (id: number) => trainingLink({ ...state, puzzle: id })
  const backHref = trainingLink(state)

  if (puzzleParam !== null) {
    return (
      <>
        <title>Puzzle · Treino · Treinador</title>
        <HealthNotices loading="review" />
        {enabled &&
          (isPuzzleId(puzzleParam) ? (
            <PuzzlePage
              id={Number(puzzleParam)}
              enabled={enabled}
              today={today}
              backHref={backHref}
              onOpen={(id) => navigate(puzzleHref(id), { replace: true })}
            />
          ) : (
            <>
              <BackLink to={backHref} />
              <Notice title="Puzzle não encontrado">
                <p>O endereço não tem um puzzle válido. Escolha um na fila ou no mapa de treino.</p>
              </Notice>
            </>
          ))}
      </>
    )
  }

  return (
    <>
      <title>Treino · Treinador</title>
      <PageHeader title="Treino" subtitle="Puzzles feitos com os seus próprios erros." />
      <HealthNotices loading="list" />

      {enabled && (
        <>
          <nav className="view-tabs" aria-label="Visões do treino">
            {TABS.map(([key, label]) => (
              <Link
                key={key}
                to={trainingLink({ view: key })}
                aria-current={view === key ? 'page' : undefined}
              >
                {label}
              </Link>
            ))}
          </nav>

          {view === 'today' && <TodayView enabled={enabled} today={today} puzzleHref={puzzleHref} />}
          {view === 'map' &&
            (trail ? (
              <TrailView
                enabled={enabled}
                today={today}
                trail={trail}
                state={state.state}
                page={state.page}
                puzzleHref={puzzleHref}
                onState={(next) => navigate(trainingLink({ view, trail, state: next }))}
                onPage={(page, replace) =>
                  navigate(trainingLink({ view, trail, state: state.state, page }), { replace })
                }
              />
            ) : (
              <MapView enabled={enabled} today={today} />
            ))}
          {view === 'stats' && (
            <StatsView
              enabled={enabled}
              today={today}
              days={state.days}
              onDays={(days) => navigate(trainingLink({ view, days }))}
            />
          )}
        </>
      )}
    </>
  )
}
