import { useEffect, useRef, useState, type ReactNode, type Ref } from 'react'
import { Link } from 'react-router'
import { generateTips, getTipsSummary, toApiError } from '../../api/client'
import type { GenerateBody, TimeClass, TipsErrorCode, TipsGeneration, TipsStatus } from '../../api/types'
import { formatCount, formatNumber } from '../../format'
import type { RefreshStatus } from '../../hooks/useTrainingData'
import { useResource } from '../../hooks/useResource'
import {
  DISCARD_TEXT,
  ERROR_HELP,
  noValidTipsHelp,
  ERROR_TITLE,
  RETRY_HELPS,
  sentText,
  STEP_TEXT,
  TIME_CLASS_OPTIONS,
  TIME_CLASS_SCOPE_TEXT,
  tipsLink,
} from '../../tips'
import { Card } from '../Card'
import { Notice } from '../Notice'
import { RequestError } from '../openings/shared'
import { ConnectionNotice } from '../training/shared'
import { clock, NoAnalysisTips, PROXY_TEXT } from './shared'

interface Props {
  status: TipsStatus
  refresh: RefreshStatus
  timeClass: TimeClass | null
  onTimeClass: (value: TimeClass | null) => void
  /** Endereço da aba de auditoria (com o mesmo filtro). */
  auditHref: string
  /** A geração começou: consultar o estado já. */
  onStarted: () => void
  /** A geração que esta tela iniciou terminou com um lote novo. */
  onGenerated: (batch: number) => void
  /** O servidor reaproveitou um lote: abri-lo. */
  onReused: (batch: number) => void
}

interface Message {
  tone: 'info' | 'danger'
  title: string
  text: ReactNode
}

/** Gerar dicas: confirmação quando o destino é externo, andamento, falha e resultado. */
export function GeneratePanel({ status, refresh, timeClass, onTimeClass, auditHref, onStarted, onGenerated, onReused }: Props) {
  const generation = status.generation
  const running = generation.state === 'running'
  const external = status.destination ? !status.destination.local : false

  const [sending, setSending] = useState(false)
  const [confirming, setConfirming] = useState(false)
  const [force, setForce] = useState(false)
  const [message, setMessage] = useState<Message | null>(null)
  const [reused, setReused] = useState<number | null>(null)
  const [nonce, setNonce] = useState(0)
  // `started_at` da geração que esta tela iniciou: só ela é anunciada como "dicas geradas".
  const [startedHere, setStartedHere] = useState<string | null>(null)
  // Depois de confirmar o envio, o foco segue o andamento: aviso "Gerando…" e depois o resultado.
  // A tela viu a geração dela rodando: se depois o servidor aparece sem ela, foi interrompida.
  const [seenRunning, setSeenRunning] = useState(false)
  const announced = useRef<string | null>(null)
  const [follow, setFollow] = useState<'running' | 'finish' | null>(null)
  const runningRef = useRef<HTMLDivElement>(null)
  const outcomeRef = useRef<HTMLDivElement>(null)
  const button = useRef<HTMLButtonElement>(null)
  const alive = useRef(true)
  useEffect(() => {
    alive.current = true
    return () => {
      alive.current = false
    }
  }, [])

  const blocked = !status.configured || running || sending

  function start(forceNew = false) {
    if (blocked) return
    setMessage(null)
    setReused(null)
    setStartedHere(null)
    setSeenRunning(false)
    setForce(forceNew)
    if (external) setConfirming(true)
    else void submit({ ...(timeClass && { time_class: timeClass }), ...(forceNew && { force: true }) })
  }

  async function submit(body: GenerateBody) {
    setSending(true)
    try {
      const result = await generateTips(body)
      if (!alive.current) return
      setConfirming(false)
      if (result.reused && result.batch !== null) {
        setReused(result.batch)
        onReused(result.batch)
        setFollow('finish')
      } else {
        setStartedHere(result.generation.started_at)
        onStarted()
        setFollow('running')
      }
    } catch (failure) {
      if (!alive.current) return
      const error = toApiError(failure)
      setMessage(messageFor(error.code, error.message))
      if (error.code !== 'summary_changed') setFollow('finish')
      if (error.code === 'summary_changed') {
        setNonce((n) => n + 1) // confere o resumo novo antes de enviar
      } else if (error.code !== 'send_confirmation_required') {
        setConfirming(false)
      }
      if (error.code === 'tips_in_progress' || error.code === 'llm_not_configured') onStarted()
    } finally {
      if (alive.current) setSending(false)
    }
  }

  function cancel() {
    setConfirming(false)
    // O foco volta ao botão que abriu a confirmação.
    queueMicrotask(() => button.current?.focus())
  }

  const mine = startedHere !== null && generation.started_at === startedHere
  const result = generation.state === 'idle' ? generation.result : null

  const onGeneratedRef = useRef(onGenerated)
  onGeneratedRef.current = onGenerated
  useEffect(() => {
    if (mine && running) setSeenRunning(true)
  }, [mine, running])
  useEffect(() => {
    if (mine && !running && result?.outcome === 'saved' && result.batch !== null && announced.current !== startedHere) {
      announced.current = startedHere
      onGeneratedRef.current(result.batch)
    }
  }, [mine, running, result, startedHere])
  useEffect(() => {
    if (follow === 'running' && running) {
      runningRef.current?.focus()
      setFollow('finish')
    } else if (follow === 'running' && !running && mine && generation.finished_at) {
      setFollow('finish') // terminou antes de a tela ver o "rodando"
    }
  }, [follow, running, mine, generation.finished_at])
  useEffect(() => {
    if (follow === 'finish' && !running && !sending && outcomeRef.current) {
      outcomeRef.current.focus()
      setFollow(null)
    }
  })

  // Um aviso de resultado por vez: o mais novo esconde os antigos.
  const interrupted =
    startedHere !== null &&
    seenRunning &&
    !mine &&
    generation.state === 'idle' &&
    generation.started_at === null &&
    generation.result === null
  const quiet = !sending && !confirming
  type Outcome = 'running' | 'reused' | 'interrupted' | 'failed' | 'no_tips' | 'saved' | 'last' | null
  let outcome: Outcome = null
  if (running) outcome = 'running'
  else if (message) outcome = null
  else if (reused !== null) outcome = 'reused'
  else if (quiet) {
    if (interrupted) outcome = 'interrupted'
    else if (generation.state === 'failed' && generation.error) outcome = 'failed'
    else if (result?.outcome === 'no_tips' && mine) outcome = 'no_tips'
    else if (result?.outcome === 'saved' && result.batch !== null && mine) outcome = 'saved'
    else if (result && generation.finished_at) outcome = 'last'
  }

  const hint = !status.configured
    ? 'Ligue o modelo no .env para gerar dicas (veja “Modelo de linguagem”).'
    : running
      ? 'Há uma geração em andamento.'
      : null

  return (
    <Card title="Gerar dicas">
      <p className="muted">
        O programa calcula os números; o modelo só os interpreta. Nada é enviado sem o seu clique
        {external ? ', e este destino pede a sua confirmação' : ''}.
      </p>
      <div className="generate-row">
        <label className="field">
          Partidas consideradas
          <select
            value={timeClass ?? ''}
            onChange={(event) => onTimeClass((event.target.value || null) as TimeClass | null)}
          >
            <option value="">Todas as partidas</option>
            {TIME_CLASS_OPTIONS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </label>
        <button
          ref={button}
          type="button"
          className="button"
          aria-disabled={blocked}
          aria-describedby={hint ? 'generate-hint' : undefined}
          onClick={() => start(false)}
        >
          {running ? 'Gerando…' : 'Gerar dicas'}
        </button>
      </div>
      <p className="support">{TIME_CLASS_SCOPE_TEXT}</p>
      {hint && (
        <p id="generate-hint" className="support">
          {hint}
        </p>
      )}

      <ConnectionNotice status={refresh} />

      {confirming && (
        <ConfirmSend
          key={nonce}
          status={status}
          timeClass={timeClass}
          force={force}
          auditHref={auditHref}
          sending={sending}
          onCancel={cancel}
          onConfirm={(hash) =>
            void submit({
              confirm_send: true,
              summary_hash: hash,
              ...(timeClass && { time_class: timeClass }),
              ...(force && { force: true }),
            })
          }
        />
      )}

      {message && (
        <Notice title={message.title} tone={message.tone} focusRef={outcomeRef}>
          <p>{message.text}</p>
        </Notice>
      )}

      {outcome === 'reused' && (
        <Notice title="Nada mudou desde a última geração" focusRef={outcomeRef}>
          <p>
            Estas dicas (lote {reused}) foram reaproveitadas: o resumo é o mesmo, então{' '}
            <strong>nada foi enviado ao provedor</strong>.
          </p>
          <button type="button" className="button button-secondary" onClick={() => start(true)}>
            Gerar um lote novo mesmo assim
          </button>
        </Notice>
      )}

      {outcome === 'running' && (
        <Notice title="Gerando as dicas…" focusRef={runningRef}>
          <progress className="sync-progress" aria-label="Geração das dicas em andamento" />
          <p>
            {generation.step ? STEP_TEXT[generation.step] : STEP_TEXT.waiting_provider}
            {generation.started_at && ` Começou às ${clock(generation.started_at)}.`}
          </p>
          <p className="support">
            Modelos locais podem levar alguns minutos. Pode sair desta tela: a geração continua no servidor.
            {refresh.live && ' Esta tela se atualiza sozinha.'}
          </p>
        </Notice>
      )}

      {outcome === 'interrupted' && (
        <Notice title="A geração foi interrompida" tone="danger" focusRef={outcomeRef}>
          <p>O servidor reiniciou durante a geração e ela se perdeu. Gere de novo.</p>
          <p className="support">As dicas já salvas continuam disponíveis; nada foi apagado.</p>
          <button type="button" className="button button-secondary" aria-disabled={blocked} onClick={() => start(false)}>
            Gerar de novo
          </button>
        </Notice>
      )}

      {outcome === 'failed' && (
        <FailedNotice generation={generation} blocked={blocked} outcomeRef={outcomeRef} onRetry={() => start(force)} />
      )}

      {outcome === 'no_tips' && (
        <Notice title="Nenhuma dica desta vez" focusRef={outcomeRef}>
          <p>{generation.message ?? 'Os dados ainda não sustentam dicas; analise mais partidas.'}</p>
          <p className="support">Isto não é uma falha: o modelo respondeu, mas não havia o que sugerir. Nada foi salvo.</p>
          <div className="button-row">
            <Link className="button button-secondary" to="/">
              Ir ao Painel
            </Link>
            <Link className="button button-secondary" to="/partidas">
              Ver as partidas
            </Link>
          </div>
        </Notice>
      )}

      {outcome === 'saved' && result?.batch != null && (
        <Notice title="Dicas geradas" focusRef={outcomeRef}>
          <p>
            {formatCount(result.tips, 'dica foi salva', 'dicas foram salvas')} no lote {result.batch}
            {result.retried && ' (o modelo precisou de uma segunda tentativa)'}.{' '}
            <Link className="text-link" to={tipsLink({ batch: result.batch, timeClass })}>
              Ver o lote
            </Link>
          </p>
          {result.discarded.length > 0 && (
            <details>
              <summary>
                {formatCount(
                  result.discarded.length,
                  'dica descartada pela verificação',
                  'dicas descartadas pela verificação',
                )}
              </summary>
              <ul className="plain-list">
                {result.discarded.map((item, index) => (
                  <li key={index}>
                    “{item.title}”: {DISCARD_TEXT[item.reason] ?? item.reason}
                  </li>
                ))}
              </ul>
            </details>
          )}
        </Notice>
      )}

      {outcome === 'last' && result && generation.finished_at && (
        <p className="support">
          Última geração neste servidor, às {clock(generation.finished_at)}:{' '}
          {result.outcome === 'saved' && result.batch !== null
            ? `${formatCount(result.tips, 'dica', 'dicas')} no lote ${result.batch}.`
            : 'os dados ainda não sustentavam dicas.'}
        </p>
      )}
    </Card>
  )
}

function messageFor(code: string, text: string): Message {
  switch (code) {
    case 'summary_empty':
      return {
        tone: 'info',
        title: 'Ainda não há partidas analisadas',
        text: (
          <>
            {text} <Link to="/">Ir ao Painel</Link>
          </>
        ),
      }
    case 'summary_changed':
      return {
        tone: 'info',
        title: 'O resumo mudou desde que você o conferiu',
        text: 'Chegaram partidas ou análises novas. Confira o resumo atualizado e confirme de novo.',
      }
    case 'tips_in_progress':
      return { tone: 'info', title: 'Já existe uma geração em andamento', text: 'Aguarde ela terminar.' }
    case 'llm_not_configured':
      return { tone: 'danger', title: 'O modelo não está configurado', text }
    default:
      return { tone: 'danger', title: 'Não foi possível gerar as dicas', text }
  }
}

interface ConfirmProps {
  status: TipsStatus
  timeClass: TimeClass | null
  /** Lote novo mesmo assim: o servidor não reaproveita, sempre envia. */
  force: boolean
  auditHref: string
  sending: boolean
  onCancel: () => void
  onConfirm: (hash: string) => void
}

/** Confirmação explícita antes de enviar o resumo para fora desta máquina. */
function ConfirmSend({ status, timeClass, force, auditHref, sending, onCancel, onConfirm }: ConfirmProps) {
  const title = useRef<HTMLHeadingElement>(null)
  useEffect(() => {
    title.current?.focus()
  }, [])
  const summary = useResource(true, `confirm:${timeClass ?? ''}`, () => getTipsSummary(timeClass ?? undefined))
  const data = summary.data
  const keyPositions = Array.isArray(data?.summary.key_positions) ? data.summary.key_positions.length : 0
  const ready = Boolean(data) && !data?.empty && !sending

  return (
    <section
      className="card confirm-send"
      aria-labelledby="confirm-send-title"
      onKeyDown={(event) => {
        if (event.key === 'Escape') onCancel()
      }}
    >
      <h3 id="confirm-send-title" ref={title} tabIndex={-1}>
        Confirmar o envio
      </h3>
      <p>
        Isto {force ? 'vai enviar' : 'envia'} um <strong>resumo das suas estatísticas</strong> para{' '}
        <strong>{status.destination?.host}</strong>, que fica <strong>fora desta máquina</strong>, usando o modelo{' '}
        {status.model}.
      </p>
      {!force && (
        <p className="support">
          Se o resumo for igual ao do último lote, o servidor reaproveita esse lote e não envia nada.
        </p>
      )}
      {status.destination?.via_proxy && <p><strong>{PROXY_TEXT}</strong> A URL do proxy não é mostrada.</p>}
      {summary.error ? (
        <RequestError title="Não foi possível montar o resumo" error={summary.error} onRetry={summary.reload} />
      ) : !data ? (
        <p role="status">Montando o resumo…</p>
      ) : data.empty ? (
        <NoAnalysisTips />
      ) : (
        <ul className="plain-list">
          <li>Tamanho estimado: cerca de {formatNumber(data.estimated_tokens)} tokens.</li>
          <li>
            {keyPositions > 0
              ? `Inclui ${formatCount(keyPositions, 'posição-chave', 'posições-chave')} (posição no tabuleiro, lances e perda).`
              : 'Não inclui nenhuma posição de tabuleiro.'}
          </li>
          <li>
            Datas: só o dia da primeira e da última partida (e dois períodos de 30 dias a partir delas), nenhuma data por
            partida.
          </li>
          <li>Nunca vão: PGN, seu nome de usuário, adversários, ratings nem a chave.</li>
        </ul>
      )}
      <p>
        <Link className="text-link" to={auditHref}>
          Ver exatamente o que será enviado
        </Link>
      </p>
      <div className="button-row">
        <button
          type="button"
          className="button"
          aria-disabled={!ready}
          onClick={() => {
            if (ready && data) onConfirm(data.hash)
          }}
        >
          {sending ? 'Enviando…' : 'Enviar e gerar dicas'}
        </button>
        <button type="button" className="button button-secondary" onClick={onCancel}>
          Cancelar
        </button>
      </div>
    </section>
  )
}

function FailedNotice({
  generation,
  blocked,
  outcomeRef,
  onRetry,
}: {
  generation: TipsGeneration
  blocked: boolean
  outcomeRef: Ref<HTMLDivElement>
  onRetry: () => void
}) {
  const code = generation.error as TipsErrorCode
  const sent = sentText(generation.data_may_have_been_sent)
  // O servidor costuma dizer isso na própria mensagem; não repetir.
  const said = /nada foi enviado|pode ter chegado/i.test(generation.message ?? '')
  return (
    <Notice title={ERROR_TITLE[code] ?? 'Falha ao gerar as dicas'} tone="danger" focusRef={outcomeRef}>
      {generation.message && <p>{generation.message}</p>}
      {sent && !said && (
        <p>
          <strong>{sent}</strong>
        </p>
      )}
      {code === 'no_valid_tips' ? (
        <p>{noValidTipsHelp(generation.result?.discard_reasons)}</p>
      ) : (
        ERROR_HELP[code] && <p>{ERROR_HELP[code]}</p>
      )}
      <p className="support">As dicas já salvas continuam disponíveis; nada foi apagado.</p>
      {(RETRY_HELPS[code] ?? true) && (
        <button type="button" className="button button-secondary" aria-disabled={blocked} onClick={onRetry}>
          Tentar de novo
        </button>
      )}
    </Notice>
  )
}
