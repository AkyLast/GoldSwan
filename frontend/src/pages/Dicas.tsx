import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router'
import { HealthNotices } from '../components/HealthNotices'
import { useLayoutContext } from '../components/Layout'
import { Loading } from '../components/Loading'
import { PageHeader } from '../components/PageHeader'
import { RequestError } from '../components/openings/shared'
import { AuditView } from '../components/tips/AuditView'
import { GeneratePanel } from '../components/tips/GeneratePanel'
import { HistoryView } from '../components/tips/HistoryView'
import { StatusCard } from '../components/tips/StatusCard'
import { TipsView } from '../components/tips/TipsView'
import { useTipsStatus } from '../hooks/useTipsStatus'
import { readTipsParams, tipsLink, type TipsView as View } from '../tips'

const TABS: [View, string][] = [
  ['tips', 'Dicas'],
  ['audit', 'O que será enviado'],
  ['history', 'Histórico'],
]

export function Dicas() {
  const { health } = useLayoutContext()
  const enabled = health.kind === 'ok' && Boolean(health.username)
  // A URL guarda a aba, o lote, o filtro de controle de tempo e o filtro de dicas.
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const state = readTipsParams(params)
  const { view, batch, timeClass, show } = state

  const status = useTipsStatus(enabled)
  const generation = status.data?.generation

  // Uma geração que termina (ou falha) recarrega a lista e o histórico.
  const [version, setVersion] = useState(0)
  const doneKey =
    generation && generation.state !== 'running'
      ? `${generation.state}|${generation.finished_at}|${generation.result?.batch ?? ''}`
      : null
  const lastDone = useRef<string | null | undefined>(undefined)
  useEffect(() => {
    if (doneKey === null) return
    if (lastDone.current !== undefined && lastDone.current !== doneKey) setVersion((n) => n + 1)
    lastDone.current = doneKey
  }, [doneKey])

  return (
    <>
      <title>Dicas · Treinador</title>
      <PageHeader title="Dicas" subtitle="Sugestões de estudo a partir dos seus números, interpretadas por um modelo de linguagem." />
      <HealthNotices loading="cards" />

      {enabled &&
        (status.error ? (
          <RequestError title="Não foi possível carregar o estado das dicas" error={status.error} onRetry={status.reload} />
        ) : !status.data ? (
          <Loading label="Carregando…" variant="cards" />
        ) : (
          <>
            <StatusCard status={status.data} />
            <div>
              <GeneratePanel
                status={status.data}
                refresh={status.refresh}
                timeClass={timeClass}
                onTimeClass={(next) => navigate(tipsLink({ ...state, timeClass: next }), { replace: true })}
                auditHref={tipsLink({ view: 'audit', timeClass })}
                onStarted={() => {
                  status.reload()
                  setVersion((n) => n + 1)
                }}
                onGenerated={(id) => {
                  // Com um lote fixo na URL, a lista acompanha o lote novo.
                  if (view === 'tips' && batch !== null && batch !== id) {
                    navigate(tipsLink({ batch: id, timeClass, show }), { replace: true })
                  }
                }}
                onReused={(id) => {
                  setVersion((n) => n + 1)
                  navigate(tipsLink({ batch: id, timeClass, show }))
                }}
              />
            </div>

            <nav className="view-tabs" aria-label="Visões das dicas">
              {TABS.map(([key, label]) => (
                <Link
                  key={key}
                  to={tipsLink({ view: key, batch: key === 'tips' ? batch : null, timeClass, show })}
                  aria-current={view === key ? 'page' : undefined}
                >
                  {label}
                </Link>
              ))}
            </nav>

            {view === 'tips' && (
              <TipsView
                enabled={enabled}
                batch={batch}
                show={show}
                timeClass={timeClass}
                configured={status.data.configured}
                version={version}
                onShow={(next) => navigate(tipsLink({ ...state, show: next }), { replace: true })}
              />
            )}
            {view === 'audit' && (
              <AuditView enabled={enabled} timeClass={timeClass} status={status.data} version={version} />
            )}
            {view === 'history' && (
              <HistoryView enabled={enabled} version={version} current={batch} timeClass={timeClass} />
            )}
          </>
        ))}
    </>
  )
}
