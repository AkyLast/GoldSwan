import { Link } from 'react-router'
import { getPuzzles } from '../../api/client'
import type { PuzzleState } from '../../api/types'
import { formatCount } from '../../format'
import { useTrainingData } from '../../hooks/useTrainingData'
import {
  PHASE_LABEL,
  STATES,
  STATE_LABEL,
  THEME_HINT,
  THEME_LABEL,
  TRAIL_PAGE_SIZE,
  trainingLink,
  type TrailFilter,
} from '../../training'
import { Card } from '../Card'
import { Loading } from '../Loading'
import { Pagination, RequestError } from '../openings/shared'
import { PuzzleRow, TrainingNotices } from './shared'

interface TrailViewProps {
  enabled: boolean
  today: string
  trail: TrailFilter
  state: PuzzleState | null
  page: number
  onState: (state: PuzzleState | null) => void
  onPage: (page: number, replace?: boolean) => void
  puzzleHref: (id: number) => string
}

/** Os puzzles de uma trilha, na ordem em que são liberados (maior perda primeiro). */
export function TrailView({ enabled, today, trail, state, page, onState, onPage, puzzleHref }: TrailViewProps) {
  const query = {
    ...(trail.phase && { phase: trail.phase }),
    ...(trail.theme && { theme: trail.theme }),
    ...(state && { state }),
    sort: 'loss' as const,
    limit: TRAIL_PAGE_SIZE,
    offset: (page - 1) * TRAIL_PAGE_SIZE,
    today,
  }
  const list = useTrainingData(enabled, `trail:${JSON.stringify(query)}`, () => getPuzzles(query))
  const data = list.data
  const pages = data ? Math.max(1, Math.ceil(data.total / TRAIL_PAGE_SIZE)) : 1

  return (
    <>
      <Link className="text-link" to={trainingLink({ view: 'map' })}>
        ← Voltar ao mapa de treino
      </Link>
      <Card
        title={[trail.theme && THEME_LABEL[trail.theme], trail.phase && PHASE_LABEL[trail.phase]]
          .filter(Boolean)
          .join(' · ')}
      >
        {trail.theme && <p className="muted">{THEME_HINT[trail.theme]}</p>}
        <label className="field">
          Mostrar
          <select value={state ?? ''} onChange={(e) => onState((e.target.value || null) as PuzzleState | null)}>
            <option value="">Todos</option>
            {STATES.map((value) => (
              <option key={value} value={value}>
                {STATE_LABEL[value]}
              </option>
            ))}
          </select>
        </label>

        {list.error ? (
          <RequestError title="Não foi possível carregar a trilha" error={list.error} onRetry={list.reload} />
        ) : !data ? (
          <Loading label="Carregando a trilha…" variant="list" />
        ) : (
          <>
            <TrainingNotices generation={data.generation} status={list.status} />
            {data.total === 0 ? (
              <p className="empty">
                {state ? 'Nenhum puzzle neste estado.' : 'Esta trilha ainda não tem puzzles.'}
              </p>
            ) : (
              <>
                <p className="muted" role="status">
                  {formatCount(data.total, 'puzzle', 'puzzles')}
                  {data.total > TRAIL_PAGE_SIZE && ` · página ${Math.min(page, pages)} de ${pages}`}
                </p>
                <ul className="puzzle-list" aria-label="Puzzles da trilha">
                  {data.items.map((item) => (
                    <PuzzleRow
                      key={item.id}
                      item={item}
                      today={today}
                      href={puzzleHref(item.id)}
                      action={item.locked ? 'Treinar este erro' : item.progress ? 'Rever' : 'Resolver'}
                    />
                  ))}
                </ul>
                <Pagination page={page} pages={pages} onPage={onPage} label="Páginas da trilha" />
              </>
            )}
          </>
        )}
      </Card>
    </>
  )
}
