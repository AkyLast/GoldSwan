import type { SyncProgress, SyncStatus } from '../api/types'
import { formatCount, formatMonth } from '../format'
import { Notice } from './Notice'

interface SyncPanelProps {
  status: SyncStatus | null
  requestError: string | null
}

/** Progresso, resultado e erros da sincronização. Não mostra nada quando não há o que dizer. */
export function SyncPanel({ status, requestError }: SyncPanelProps) {
  return (
    <>
      {requestError && (
        <Notice title="Problema na sincronização" tone="danger">
          <p>{requestError}</p>
        </Notice>
      )}

      {status?.state === 'running' && <Running progress={status.progress} />}

      {status?.state === 'completed' && status.progress && (
        <Notice title="Sincronização concluída">
          <p>{totals(status.progress)}</p>
        </Notice>
      )}

      {status?.state === 'failed' && (
        <Notice title="A sincronização falhou" tone="danger">
          <p>{status.error?.message}</p>
          {status.progress && (
            <p className="muted">
              Antes da falha: {totals(status.progress)} O que foi salvo continua no banco; sincronize
              de novo para continuar.
            </p>
          )}
        </Notice>
      )}
    </>
  )
}

function totals(progress: SyncProgress): string {
  const added = formatCount(progress.games_added, 'partida nova', 'partidas novas')
  const ignored = formatCount(progress.games_ignored, 'ignorada', 'ignoradas')
  return `${added}, ${ignored}.`
}

function Running({ progress }: { progress: SyncProgress | null }) {
  const total = progress?.months_total ?? null
  const done = progress?.months_done ?? 0

  return (
    // Sem role="status" no bloco todo: os números mudam a cada consulta e seriam anunciados sem parar.
    <section className="card notice" aria-label="Progresso da sincronização">
      <p className="notice-title" role="status">
        Sincronizando partidas…
      </p>
      {/* Sem value a barra fica indeterminada, enquanto a lista de meses não chega. */}
      <progress
        className="sync-progress"
        aria-label="Meses baixados"
        {...(total ? { value: done, max: total } : {})}
      />
      {progress && (
        <p className="muted">
          {total === null ? 'Buscando a lista de meses. ' : `${done} de ${total} meses. `}
          {progress.current_month && `Baixando ${formatMonth(progress.current_month)}. `}
          {totals(progress)}
        </p>
      )}
    </section>
  )
}
