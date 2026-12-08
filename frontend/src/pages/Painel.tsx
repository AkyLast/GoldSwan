import { useCallback, useState } from 'react'
import { AnalysisPanel } from '../components/AnalysisPanel'
import { Filters, NO_FILTERS, periodStart, type FilterValues } from '../components/Filters'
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
import { OPENINGS_LIMIT, useStats } from '../hooks/useStats'
import { useSync } from '../hooks/useSync'

export function Painel() {
  const { health, retryHealth } = useLayoutContext()
  const username = health.kind === 'ok' ? health.username : null
  const enabled = Boolean(username)

  const [filters, setFilters] = useState<FilterValues>(NO_FILTERS)
  const [reloadKey, setReloadKey] = useState(0)
  const reload = useCallback(() => setReloadKey((n) => n + 1), [])

  // Conta o progresso da análise: só os números de erros mudam com ele.
  const [analysisVersion, setAnalysisVersion] = useState(0)
  const onAnalysisProgress = useCallback(() => setAnalysisVersion((n) => n + 1), [])

  const color = filters.color || undefined
  const from = periodStart(filters.period)
  const time_class = filters.timeClass || undefined
  const stats = useStats(enabled, { color, from, time_class }, reloadKey)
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

      {health.kind === 'loading' && <Notice title="Carregando…" />}

      {health.kind === 'unreachable' && (
        <Notice title="Servidor fora do ar" tone="danger">
          <p>Não foi possível falar com o back-end. Confira se ele está rodando.</p>
          <button type="button" className="button button-secondary" onClick={retryHealth}>
            Tentar de novo
          </button>
        </Notice>
      )}

      {health.kind === 'ok' && !health.username && (
        <Notice title="Usuário não configurado">
          <p>
            Defina <code>CHESSCOM_USERNAME</code> no arquivo <code>.env</code> da raiz do projeto e
            reinicie o servidor.
          </p>
          <button type="button" className="button button-secondary" onClick={retryHealth}>
            Verificar de novo
          </button>
        </Notice>
      )}

      {enabled && (
        <>
          <SyncPanel status={sync.status} requestError={sync.requestError} />

          {emptyDatabase && !sync.syncing && (
            <Notice title="Nenhuma partida por aqui ainda">
              <p>
                {lastSuccess
                  ? 'A sincronização não encontrou partidas de xadrez padrão para este usuário.'
                  : 'Clique em "Sincronizar partidas" para baixar o seu histórico do Chess.com.'}
              </p>
            </Notice>
          )}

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
              <PhaseErrors
                errors={errors.data}
                requestError={errors.error}
                onReload={errors.retry}
                color={color}
              />
              <OpeningsTable
                openings={stats.data ? toOpeningRows(stats.data.openings) : []}
                emptyMessage={
                  !stats.data
                    ? 'Carregando…'
                    : filtered
                      ? 'Nenhuma partida com esses filtros.'
                      : undefined
                }
                footnote={
                  stats.data?.openings.length === OPENINGS_LIMIT
                    ? `Mostrando as ${OPENINGS_LIMIT} aberturas mais jogadas.`
                    : undefined
                }
              />
            </div>
          )}
        </>
      )}
    </>
  )
}
