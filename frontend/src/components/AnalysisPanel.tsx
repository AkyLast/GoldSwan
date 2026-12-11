import { useState, type FormEvent } from 'react'
import type { AnalysisParams, AnalysisStatus, TimeClass } from '../api/types'
import { formatCount } from '../format'
import { Card } from './Card'
import { Loading } from './Loading'
import { TIME_CLASSES } from './Filters'

const DEFAULT_LIMIT = '100'
const MAX_LIMIT = 10_000

interface AnalysisPanelProps {
  status: AnalysisStatus | null
  requestError: string | null
  starting: boolean
  onStart: (params: AnalysisParams) => void
  onStop: () => void
  /** Relê o estado (depois de uma falha ou de instalar o Stockfish). */
  onReload: () => void
}

export function AnalysisPanel(props: AnalysisPanelProps) {
  const { status, requestError, starting, onStart, onStop, onReload } = props
  const [limit, setLimit] = useState(DEFAULT_LIMIT)
  const [timeClass, setTimeClass] = useState<TimeClass | ''>('')

  const active = status?.state === 'running' || status?.state === 'stopping'
  const limitNumber = Number(limit)
  const validLimit = Number.isInteger(limitNumber) && limitNumber >= 1 && limitNumber <= MAX_LIMIT

  function submit(event: FormEvent) {
    event.preventDefault()
    onStart({ limit: limitNumber, time_class: timeClass || undefined })
  }

  if (status && !active && !requestError && status.pending_games === 0 && status.engine.available && status.state !== 'failed') {
    return (
      <section className="status-line" aria-label="Análise das partidas">
        <p className="muted">
          Nenhuma partida pendente de análise. {status.engine.version ?? 'Stockfish'}, profundidade{' '}
          {status.engine.depth}.
        </p>
        <Outcome status={status} />
      </section>
    )
  }

  return (
    <Card title="Análise das partidas">
      {/* Sem role="alert": é um bloco secundário e não deve interromper quem usa leitor de tela. */}
      {requestError && (
        <p className="text-danger" role="status">
          {requestError}
        </p>
      )}

      {!status && !requestError && <Loading label="Carregando o estado da análise…" />}

      {!status && requestError && (
        <button type="button" className="button button-secondary" onClick={onReload}>
          Recarregar análise
        </button>
      )}

      {status && (
        <>
          <p className="muted">
            {status.pending_games === 0
              ? 'Nenhuma partida pendente de análise.'
              : `${formatCount(status.pending_games, 'partida pendente', 'partidas pendentes')} de análise.`}
            {status.engine.available &&
              ` ${status.engine.version ?? 'Stockfish'}, profundidade ${status.engine.depth}.`}
          </p>

          {!status.engine.available && (
            <div className="callout" role="status">
              <p className="notice-title">Stockfish não encontrado</p>
              <p>
                A análise precisa do Stockfish no computador onde o back-end roda. Instale-o ou
                informe o caminho em <code>STOCKFISH_PATH</code> no arquivo <code>.env</code> e
                reinicie o servidor.
              </p>
              <button type="button" className="button button-secondary" onClick={onReload}>
                Verificar o Stockfish de novo
              </button>
            </div>
          )}

          <Outcome status={status} />

          {active ? (
            <div>
              <button
                type="button"
                className="button button-secondary"
                onClick={onStop}
                disabled={status.state === 'stopping'}
              >
                {status.state === 'stopping' ? 'Parando…' : 'Parar análise'}
              </button>
            </div>
          ) : (
            <form className="filters analysis-form" onSubmit={submit} noValidate>
              <label className="field">
                Máximo de partidas
                <input
                  type="number"
                  min={1}
                  max={MAX_LIMIT}
                  step={1}
                  value={limit}
                  onChange={(e) => setLimit(e.target.value)}
                  aria-invalid={!validLimit}
                />
              </label>
              <label className="field">
                Controle de tempo a analisar
                <select
                  value={timeClass}
                  onChange={(e) => setTimeClass(e.target.value as TimeClass | '')}
                >
                  <option value="">Todos</option>
                  {TIME_CLASSES.map(({ value, label }) => (
                    <option key={value} value={value}>
                      {label}
                    </option>
                  ))}
                </select>
              </label>
              <button
                type="submit"
                className="button"
                disabled={
                  starting || !validLimit || !status.engine.available || status.pending_games === 0
                }
              >
                {starting ? 'Iniciando…' : 'Analisar partidas'}
              </button>
              {!validLimit && (
                <p className="text-danger form-hint" role="status">
                  Informe um número de 1 a {MAX_LIMIT.toLocaleString('pt-BR')}.
                </p>
              )}
            </form>
          )}
        </>
      )}
    </Card>
  )
}

/** Progresso ou resultado da execução atual. */
function Outcome({ status }: { status: AnalysisStatus }) {
  const { state, progress, error } = status
  const done = progress?.games_done ?? 0
  const failed = progress?.games_failed ?? 0
  const total = progress?.games_total ?? 0

  const analyzed = formatCount(done, 'partida analisada', 'partidas analisadas')
  const failures = failed > 0 ? ` ${formatCount(failed, 'falhou', 'falharam')}.` : ''

  if (state === 'running' || state === 'stopping') {
    return (
      <div className="stack">
        <p className="notice-title" role="status">
          {state === 'stopping' ? 'Parando a análise…' : 'Analisando partidas…'}
        </p>
        <progress
          className="sync-progress"
          aria-label="Partidas analisadas nesta execução"
          {...(total ? { value: done + failed, max: total } : {})}
        />
        {total > 0 && (
          <p className="muted">
            {done} de {formatCount(total, 'partida analisada', 'partidas analisadas')}.{failures}
          </p>
        )}
      </div>
    )
  }

  if (state === 'completed') {
    return (
      <p role="status">
        {total === 0
          ? 'Não havia partidas pendentes para analisar.'
          : `Análise concluída: ${analyzed}.${failures}`}
      </p>
    )
  }

  if (state === 'stopped') {
    return (
      <p role="status">
        Análise parada: {analyzed} nesta execução.{failures}
      </p>
    )
  }

  if (state === 'failed') {
    return (
      <div className="callout callout-danger" role="alert">
        <p className="notice-title">A análise falhou</p>
        <p>{error?.message}</p>
        <p className="muted">
          Antes da falha: {analyzed}.{failures} O que foi concluído continua salvo; analise de novo
          para continuar.
        </p>
      </div>
    )
  }

  return null
}
