import { useCallback, useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { AnalysisPanel } from '../components/AnalysisPanel'
import { CriticalPosition } from '../components/CriticalPosition'
import {
  Filters,
  filterValuesToParams,
  periodStart,
  readFilterValues,
  type FilterValues,
} from '../components/Filters'
import { HealthNotices } from '../components/HealthNotices'
import { IndexNotice } from '../components/openings/IndexNotice'
import { KpiGrid } from '../components/KpiGrid'
import { useLayoutContext } from '../components/Layout'
import { Notice } from '../components/Notice'
import { OpeningsTable } from '../components/OpeningsTable'
import { PageHeader } from '../components/PageHeader'
import { PhaseErrors } from '../components/PhaseErrors'
import { SyncButton } from '../components/SyncButton'
import { SyncPanel } from '../components/SyncPanel'
import { EMPTY_KPIS, formatDateTime, toBlunderKpi, toKpis, toOpeningRows } from '../format'
import { useAnalysis } from '../hooks/useAnalysis'
import { useErrorStats } from '../hooks/useErrorStats'
import { useIndexStatus } from '../hooks/useIndexStatus'
import { OPENINGS_LIMIT, useStats } from '../hooks/useStats'
import { useSync } from '../hooks/useSync'
import { openingsLink } from '../openingParams'

export function Painel() {
  const { health } = useLayoutContext()
  const username = health.kind === 'ok' ? health.username : null
  const enabled = Boolean(username)

  // Os filtros ficam na URL (ADR-009): recarregar e Voltar os restauram.
  const [params, setParams] = useSearchParams()
  const filters = readFilterValues(params)
  const setFilters = (values: FilterValues) => setParams(filterValuesToParams(values))
  const { index, version: indexVersion } = useIndexStatus(enabled)
  const [reloadKey, setReloadKey] = useState(0)
  const reload = useCallback(() => setReloadKey((n) => n + 1), [])

  // Conta o progresso da análise: só os números de erros mudam com ele.
  const [analysisVersion, setAnalysisVersion] = useState(0)
  // A posição crítica só é refeita quando a análise termina, para não disputar com o motor.
  const [analysisEnds, setAnalysisEnds] = useState(0)
  const onAnalysisProgress = useCallback((running: boolean) => {
    setAnalysisVersion((n) => n + 1)
    if (!running) setAnalysisEnds((n) => n + 1)
  }, [])

  const color = filters.color || undefined
  const from = periodStart(filters.period)
  const time_class = filters.timeClass || undefined
  const stats = useStats(enabled, { color, from, time_class }, `${reloadKey}:${indexVersion}`)
  const errors = useErrorStats(enabled, { from, time_class }, `${reloadKey}:${analysisVersion}`)
  const sync = useSync({ enabled, reloadKey, onFinished: reload })
  const analysis = useAnalysis({ enabled, reloadKey, onProgress: onAnalysisProgress })

  const lastSuccess = sync.status?.last_success_at
  const subtitle = !sync.status
    ? 'Resumo das suas partidas.'
    : lastSuccess
      ? `Última sincronização: ${formatDateTime(lastSuccess)}.`
      : 'Nenhuma sincronização concluída ainda.'

  const filtered = filters.color !== '' || filters.period !== 'all' || filters.timeClass !== ''
  const emptyDatabase = !filtered && !stats.loading && stats.data?.summary.total === 0

  return (
    <>
      <title>Painel · Treinador</title>
      <PageHeader
        title={username ? `Olá, ${username}` : 'Olá'}
        subtitle={subtitle}
        action={<SyncButton onSync={sync.ready ? sync.start : undefined} syncing={sync.syncing} />}
      />

      <HealthNotices loading="cards" />

      {enabled && (
        <>
          <SyncPanel status={sync.status} requestError={sync.requestError} />

          <p className="support">
            <Link className="text-link" to="/dicas">
              Ver as dicas do treinador
            </Link>
          </p>

          {emptyDatabase && !sync.syncing && (
            <Notice title="Nenhuma partida por aqui ainda">
              <p>
                {lastSuccess
                  ? 'A sincronização não encontrou partidas de xadrez padrão para este usuário.'
                  : 'Clique em “Sincronizar partidas” para baixar o seu histórico do Chess.com.'}
              </p>
            </Notice>
          )}

          <IndexNotice index={index} />

          <AnalysisPanel
            status={analysis.status}
            requestError={analysis.requestError}
            starting={analysis.starting}
            onStart={analysis.start}
            onStop={analysis.stop}
            onReload={analysis.reread}
          />

          <Filters values={filters} onChange={setFilters} />

          {stats.error ? (
            <Notice title="Não foi possível carregar as estatísticas" tone="danger">
              <p>{stats.error.message}</p>
              <button type="button" className="button button-secondary" onClick={reload}>
                Tentar de novo
              </button>
            </Notice>
          ) : (
            <div className="results" aria-busy={stats.loading}>
              <KpiGrid
                items={[
                  ...(stats.data ? toKpis(stats.data.summary, color) : EMPTY_KPIS),
                  toBlunderKpi(errors.data, color),
                ]}
              />
              <div className="dashboard-columns">
                <div className="dashboard-main">
                  <PhaseErrors
                    errors={errors.data}
                    requestError={errors.error}
                    onReload={errors.retry}
                    color={color}
                  />
                  <OpeningsTable
                    openings={
                      stats.data ? toOpeningRows(stats.data.openings, { from, time_class }) : []
                    }
                    loading={!stats.data}
                    emptyMessage={filtered ? 'Nenhuma partida com esses filtros.' : undefined}
                    footnote={
                      stats.data?.openings.length === OPENINGS_LIMIT
                        ? `Mostrando as ${OPENINGS_LIMIT} aberturas mais jogadas.`
                        : undefined
                    }
                    moreHref={openingsLink({
                      color: color ?? 'white',
                      filters: { from, time_class },
                    })}
                  />
                </div>
                <div className="dashboard-side">
                  <CriticalPosition refreshKey={`${reloadKey}:${analysisEnds}`} />
                </div>
              </div>
            </div>
          )}
        </>
      )}
    </>
  )
}
