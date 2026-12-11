import { Link, useSearchParams } from 'react-router'
import type { Color, PeriodFilters } from '../api/types'
import { TIME_CLASSES } from '../components/Filters'
import { HealthNotices } from '../components/HealthNotices'
import { InvalidPeriod } from '../components/InvalidPeriod'
import { useLayoutContext } from '../components/Layout'
import { Notice } from '../components/Notice'
import { Deviations } from '../components/openings/Deviations'
import { IndexNotice } from '../components/openings/IndexNotice'
import { Ranking } from '../components/openings/Ranking'
import { RepertoireList } from '../components/openings/RepertoireList'
import { Study } from '../components/openings/Study'
import { PageHeader } from '../components/PageHeader'
import { isPeriodInverted } from '../gameFilters'
import { useIndexStatus } from '../hooks/useIndexStatus'
import { openingsLink, parseLine, readOpeningParams, type OpeningsView } from '../openingParams'

export function Aberturas() {
  const { health } = useLayoutContext()
  const enabled = health.kind === 'ok' && Boolean(health.username)
  // A URL é a fonte da cor, da linha e dos filtros: Voltar e recarregar funcionam.
  const [params, setParams] = useSearchParams()
  const { color, filters, view, line, move, page } = readOpeningParams(params)
  const { index, version, observe } = useIndexStatus(enabled)
  const position = view === 'tree' ? parseLine(line) : null

  /** Muda cor ou filtro, mantendo a posição e voltando à primeira página. */
  function setFilter(name: string, value: string) {
    // Digitar uma data muda o valor várias vezes: não empilhar uma entrada por tecla.
    const replace = name === 'from' || name === 'to'
    setParams(
      (current) => {
        const next = new URLSearchParams(current)
        if (value) next.set(name, value)
        else next.delete(name)
        next.delete('page')
        return next
      },
      { replace },
    )
  }

  const shared = { color, filters, version, observe }
  // O repertório não usa o período: continua aparecendo mesmo com as datas trocadas na URL.
  const inverted = view !== 'repertoire' && isPeriodInverted(filters)

  return (
    <>
      <title>Aberturas · Treinador</title>
      <PageHeader title="Aberturas" subtitle="O que você joga, onde sai da teoria e o que treinar." />
      <HealthNotices loading="table" />

      {enabled && (
        <>
          <IndexNotice index={index} />
          <ViewTabs view={view} color={color} filters={filters} />
          <OpeningFiltersBar
            color={color}
            filters={filters}
            onChange={setFilter}
            // O repertório não depende de período nem de controle de tempo.
            colorOnly={view === 'repertoire'}
          />

          {inverted ? (
            <InvalidPeriod />
          ) : (
            <>
              {view === 'ranking' && <Ranking {...shared} />}
              {view === 'repertoire' && <RepertoireList key={color} {...shared} />}
              {view === 'deviations' && (
                <Deviations
                  {...shared}
                  page={page}
                  onPage={(target, replace = false) =>
                    setParams(
                      (current) => {
                        const next = new URLSearchParams(current)
                        if (target > 1) next.set('page', String(target))
                        else next.delete('page')
                        return next
                      },
                      { replace },
                    )
                  }
                />
              )}
              {view === 'tree' &&
                (position ? (
                  <Study {...shared} position={position} move={move} page={page} />
                ) : (
                  <Notice title="Linha inválida" tone="danger">
                    <p>O endereço tem um lance impossível ou lances demais.</p>
                    <Link to={openingsLink({ color, filters, line: [] })}>
                      Ir para a posição inicial
                    </Link>
                  </Notice>
                ))}
            </>
          )}
        </>
      )}
    </>
  )
}

function ViewTabs({
  view,
  color,
  filters,
}: {
  view: OpeningsView
  color: Color
  filters: PeriodFilters
}) {
  const tabs: [OpeningsView, string, string][] = [
    ['ranking', 'Ranking', openingsLink({ color, filters })],
    ['tree', 'Árvore', openingsLink({ color, filters, line: [] })],
    ['repertoire', 'Repertório', openingsLink({ color, filters, view: 'repertoire' })],
    ['deviations', 'Desvios do repertório', openingsLink({ color, filters, view: 'deviations' })],
  ]
  return (
    <nav className="view-tabs" aria-label="Visões das aberturas">
      {tabs.map(([key, label, to]) => (
        <Link key={key} to={to} aria-current={view === key ? 'page' : undefined}>
          {label}
        </Link>
      ))}
    </nav>
  )
}

function OpeningFiltersBar({
  color,
  filters,
  onChange,
  colorOnly,
}: {
  color: Color
  filters: PeriodFilters
  onChange: (name: string, value: string) => void
  colorOnly: boolean
}) {
  return (
    <div className="filters game-filters" role="group" aria-label="Filtros das aberturas">
      <label className="field">
        Jogando de
        <select value={color} onChange={(e) => onChange('color', e.target.value)}>
          <option value="white">Brancas</option>
          <option value="black">Pretas</option>
        </select>
      </label>
      {!colorOnly && (
        <>
          <label className="field">
            Controle de tempo
            <select
              value={filters.time_class ?? ''}
              onChange={(e) => onChange('time_class', e.target.value)}
            >
              <option value="">Todos</option>
              {TIME_CLASSES.map(({ value, label }) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            De
            <input
              type="date"
              value={filters.from ?? ''}
              onChange={(e) => onChange('from', e.target.value)}
            />
          </label>
          <label className="field">
            Até
            <input
              type="date"
              value={filters.to ?? ''}
              onChange={(e) => onChange('to', e.target.value)}
            />
          </label>
        </>
      )}
    </div>
  )
}
