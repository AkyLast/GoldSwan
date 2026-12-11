import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router'
import { getTips, getTipsSummary, setTipFeedback, toApiError } from '../../api/client'
import type { Tip, TipFeedback, TipsList, TimeClass } from '../../api/types'
import { formatCount, formatDateTime } from '../../format'
import { firstSentence } from '../../today'
import { useLiveResource } from '../../hooks/useLiveResource'
import { useResource } from '../../hooks/useResource'
import {
  actionHref,
  describeStat,
  PRIORITY_LABEL,
  SHOW_OPTIONS,
  timeClassLabel,
  tipsLink,
  type TipsShow,
} from '../../tips'
import { Card } from '../Card'
import { Disclosure } from '../Disclosure'
import { Icon } from '../Icon'
import { Notice } from '../Notice'
import { Loading } from '../Loading'
import { RequestError } from '../openings/shared'
import { NoAnalysisTips } from './shared'

interface Props {
  enabled: boolean
  batch: number | null
  show: TipsShow
  timeClass: TimeClass | null
  configured: boolean
  /** Muda quando uma geração termina: recarrega a lista. */
  version: number
  onShow: (show: TipsShow) => void
}

const visible = (tip: Tip, show: TipsShow) =>
  show === 'all' ||
  (show === 'active' && tip.feedback !== 'dismissed') ||
  (show === 'useful' && tip.feedback === 'useful') ||
  (show === 'dismissed' && tip.feedback === 'dismissed')

export function TipsView({ enabled, batch, show, timeClass, configured, version, onShow }: Props) {
  const list = useLiveResource(enabled, `tips:${batch ?? 'latest'}`, version, () => getTips(batch ?? undefined))
  const data = list.data
  // Sem nenhum lote: saber se é porque não há partida analisada.
  const empty = Boolean(data) && data?.batch === null
  const summary = useResource(enabled && empty, `tips-empty:${timeClass ?? ''}:${version}`, () =>
    getTipsSummary(timeClass ?? undefined),
  )

  if (list.error) {
    const missing = list.error.code === 'batch_not_found'
    return missing ? (
      <Notice title="Lote não encontrado">
        <p>Este lote de dicas não existe. Ele pode ter sido digitado errado na URL.</p>
        <Link className="button button-secondary" to={tipsLink({ timeClass })}>
          Ver o lote mais recente
        </Link>
      </Notice>
    ) : (
      <RequestError title="Não foi possível carregar as dicas" error={list.error} onRetry={list.reload} />
    )
  }
  if (!data) return <Loading label="Carregando as dicas…" variant="list" />

  if (data.batch === null) {
    return (
      <Card title="Dicas">
        {summary.data?.empty ? (
          <NoAnalysisTips />
        ) : (
          <p className="empty">
            Você ainda não gerou dicas.{' '}
            {configured
              ? 'Use “Gerar dicas” acima; antes disso, dá para conferir o que seria enviado.'
              : 'Ligue o modelo de linguagem no .env para gerá-las; o resto do app funciona sem isso.'}
          </p>
        )}
      </Card>
    )
  }

  return <Batch data={data as TipsList & { batch: NonNullable<TipsList['batch']> }} batch={batch} show={show} onShow={onShow} timeClass={timeClass} />
}

function Batch({
  data,
  batch,
  show,
  onShow,
  timeClass,
}: {
  data: TipsList & { batch: NonNullable<TipsList['batch']> }
  batch: number | null
  show: TipsShow
  onShow: (show: TipsShow) => void
  timeClass: TimeClass | null
}) {
  const info = data.batch
  // Votos salvos nesta tela: valem para o filtro sem recarregar a lista (e somem quando ela recarrega).
  const [saved, setSaved] = useState<Record<number, Tip>>({})
  useEffect(() => setSaved({}), [data])
  const effective = (tip: Tip) => saved[tip.id] ?? tip
  // Uma dica que mudou de voto nesta tela fica onde estava até o filtro mudar (o foco não se perde).
  const [touched, setTouched] = useState<ReadonlySet<number>>(new Set())
  useEffect(() => setTouched(new Set()), [show, data])
  const shown = data.tips.filter((tip) => visible(effective(tip), show) || touched.has(tip.id))
  const hiddenDismissed =
    show === 'active'
      ? data.tips.filter((tip) => effective(tip).feedback === 'dismissed' && !shown.includes(tip)).length
      : 0

  return (
    <>
      {info.outdated && (
        <Notice title="Estas dicas estão desatualizadas">
          <p>Há partidas ou análises novas desde que elas foram geradas. Gerar de novo é com você.</p>
        </Notice>
      )}
      <Card title={`Dicas do lote ${info.id}`}>
        <p className="muted">
          Geradas em {formatDateTime(info.created_at)} por {info.model} ({info.provider}) ·{' '}
          {timeClassLabel(info.time_class)}
          {batch !== null && (
            <>
              {' · '}
              <Link className="text-link" to={tipsLink({ timeClass })}>
                Ver o lote mais recente
              </Link>
            </>
          )}
        </p>
        <label className="field">
          Mostrar
          <select value={show} onChange={(event) => onShow(event.target.value as TipsShow)}>
            {SHOW_OPTIONS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </label>

        {shown.length === 0 ? (
          <p className="empty">
            {data.tips.length === 0
              ? 'Este lote não tem dicas.'
              : show === 'active'
                ? 'Todas as dicas deste lote foram dispensadas. Escolha “Dispensadas” ou “Todas” para revê-las.'
                : 'Nenhuma dica neste filtro.'}
          </p>
        ) : (
          <ol className="tip-list" aria-label={`Dicas do lote ${info.id}`}>
            {shown.map((tip) => (
              <TipCard
                key={tip.id}
                tip={effective(tip)}
                hideDismissed={show === 'active'}
                onSaved={(next) => {
                  setSaved((current) => ({ ...current, [next.id]: next }))
                  setTouched((current) => new Set(current).add(next.id))
                }}
              />
            ))}
          </ol>
        )}
        {hiddenDismissed > 0 && (
          <p className="support">
            {formatCount(hiddenDismissed, 'dica dispensada está escondida', 'dicas dispensadas estão escondidas')}.
          </p>
        )}
      </Card>
    </>
  )
}

function TipCard({
  tip,
  hideDismissed,
  onSaved,
}: {
  tip: Tip
  hideDismissed: boolean
  onSaved: (tip: Tip) => void
}) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const alive = useRef(true)
  const undo = useRef<HTMLButtonElement>(null)
  const focusUndo = useRef(false)
  useEffect(() => {
    alive.current = true
    return () => {
      alive.current = false
    }
  }, [])

  useEffect(() => {
    if (tip.feedback === 'dismissed' && focusUndo.current) {
      focusUndo.current = false
      undo.current?.focus()
    }
  })

  async function vote(next: TipFeedback | null) {
    if (busy) return
    setBusy(true)
    setError(null)
    try {
      const saved = await setTipFeedback(tip.id, next)
      if (!alive.current) return
      // O card vira uma linha compacta com "Desfazer": o foco não se perde.
      focusUndo.current = next === 'dismissed'
      onSaved(saved)
    } catch (failure) {
      if (alive.current) setError(toApiError(failure).message)
    } finally {
      if (alive.current) setBusy(false)
    }
  }

  if (hideDismissed && tip.feedback === 'dismissed') {
    return (
      <li className="tip tip-dismissed">
        <p role="status">
          Dica dispensada: <em>{tip.title}</em>
        </p>
        <button ref={undo} type="button" className="button button-secondary" aria-disabled={busy} onClick={() => void vote(null)}>
          Desfazer
        </button>
        {error && <p role="alert" className="error-text">{error}</p>}
      </li>
    )
  }

  const href = actionHref(tip.action)
  const lead = firstSentence(tip.explanation)
  const rest = tip.explanation.replace(/\s+/g, ' ').trim().slice(lead.length).trim()
  const evidence = tip.sources
    .map((source) => describeStat(source.key, source.stat).facts.find((fact) => fact.highlight))
    .find(Boolean)
  const useful = tip.feedback === 'useful'
  return (
    <li className="tip">
      <div className="tip-head">
        <h3>{tip.title}</h3>
        <span className={`badge priority-${tip.priority}`}>{PRIORITY_LABEL[tip.priority]}</span>
      </div>
      <p>{lead}</p>
      {evidence && (
        <p className="tip-evidence">
          <strong>{evidence.value}</strong> <span className="support">{evidence.label}</span>
        </p>
      )}

      {(rest || tip.sources.length > 0) && (
        <Disclosure summary="Ver os números" className="tip-sources">
          {rest && <p>{rest}</p>}
          <p className="tip-sources-title">Números em que esta dica se apoia</p>
          <ul className="plain-list">
            {tip.sources.map((source) => {
              const view = describeStat(source.key, source.stat)
              return (
                <li key={source.key}>
                  <strong>{view.title}</strong>
                  {view.facts.length > 0 && (
                    <span className="support">
                      {' '}
                      — {view.facts.map((fact) => `${fact.label}: ${fact.value}`).join(' · ')}
                    </span>
                  )}
                </li>
              )
            })}
          </ul>
        </Disclosure>
      )}

      <div className="tip-actions">
        {tip.action && href && (
          <Link className="button" to={href}>
            {tip.action.label}
          </Link>
        )}
        <button
          type="button"
          className="button button-secondary"
          aria-pressed={useful}
          aria-label={`${useful ? 'Marcada como útil' : 'Foi útil'}: ${tip.title}`}
          aria-disabled={busy}
          onClick={() => void vote(useful ? null : 'useful')}
        >
          <Icon name="check" size={16} />
          {useful ? 'Marcada como útil' : 'Foi útil'}
        </button>
        <button
          type="button"
          className="button button-secondary"
          aria-pressed={tip.feedback === 'dismissed'}
          aria-label={`${tip.feedback === 'dismissed' ? 'Voltar a mostrar' : 'Dispensar'}: ${tip.title}`}
          aria-disabled={busy}
          onClick={() => void vote(tip.feedback === 'dismissed' ? null : 'dismissed')}
        >
          <Icon name="x" size={16} />
          {tip.feedback === 'dismissed' ? 'Voltar a mostrar' : 'Dispensar'}
        </button>
      </div>
      {error && (
        <p role="alert" className="error-text">
          {error}
        </p>
      )}
    </li>
  )
}
