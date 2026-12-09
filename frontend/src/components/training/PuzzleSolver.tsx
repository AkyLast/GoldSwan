import { useEffect, useMemo, useRef, useState, type FormEvent } from 'react'
import { Link } from 'react-router'
import { attemptPuzzle, getPuzzle, getTrainingQueue, toApiError } from '../../api/client'
import type { MoveRef, PuzzleAttempt, PuzzleDetail } from '../../api/types'
import { CLASSIFICATIONS, COLOR_NAME, RESULT_LABEL, uciSquares } from '../../chess'
import { formatDateTime, formatNumber } from '../../format'
import { useResource } from '../../hooks/useResource'
import { legalMoves } from '../../openingParams'
import {
  PHASE_LABEL,
  THEME_HINT,
  THEME_LABEL,
  fenAfter,
  lineFens,
  lineText,
  progressText,
  relativeDay,
  sanOf,
} from '../../training'
import { Board, type SquareHighlight } from '../Board'
import { Card } from '../Card'
import { Notice } from '../Notice'
import { RequestError } from '../openings/shared'
import { BackLink } from './shared'

interface PuzzlePageProps {
  id: number
  enabled: boolean
  today: string
  /** Para onde "Voltar" leva (a tela de onde o puzzle foi aberto). */
  backHref: string
  /** Abre outro puzzle no lugar deste (sem empilhar histórico). */
  onOpen: (id: number) => void
}

/** key: trocar de puzzle zera todo o estado; resposta atrasada de outro puzzle nunca chega aqui. */
export function PuzzlePage(props: PuzzlePageProps) {
  return <PuzzleLoader key={props.id} {...props} />
}

function PuzzleLoader({ id, enabled, today, backHref, onOpen }: PuzzlePageProps) {
  const resource = useResource(enabled, `${id}:${today}`, () => getPuzzle(id, today))
  const back = <BackLink to={backHref} />

  if (resource.error) {
    const missing = resource.error.code === 'puzzle_not_found' || resource.error.code === 'invalid_parameter'
    return (
      <>
        {back}
        {missing ? (
          <Notice title="Puzzle não encontrado">
            <p>Ele pode ter sido refeito ou não existir. Escolha outro na fila ou no mapa de treino.</p>
          </Notice>
        ) : (
          <RequestError title="Não foi possível carregar o puzzle" error={resource.error} onRetry={resource.reload} />
        )}
      </>
    )
  }
  if (!resource.data) {
    return (
      <>
        {back}
        <Notice title="Carregando o puzzle…" />
      </>
    )
  }
  return (
    <>
      {back}
      <Solver detail={resource.data} today={today} onOpen={onOpen} />
    </>
  )
}

interface Wrong {
  san: string
  /** Dia em que o puzzle volta, se este erro foi o que valeu no dia. */
  dueOn: string | null
}

function Solver({
  detail,
  today,
  onOpen,
}: {
  detail: PuzzleDetail
  today: string
  onOpen: (id: number) => void
}) {
  const { puzzle, game } = detail
  const [finished, setFinished] = useState<PuzzleAttempt | null>(null)
  const [wrong, setWrong] = useState<Wrong | null>(null)
  const [wrongCount, setWrongCount] = useState(0)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  // Estado de repetição: o do servidor depois da última tentativa.
  const [progress, setProgress] = useState(puzzle.progress)
  // Posição depois do lance, só enquanto o servidor responde: o tabuleiro não "desfaz" no meio.
  const [preview, setPreview] = useState<string | null>(null)
  const [step, setStep] = useState(0)
  const [next, setNext] = useState<{ busy: boolean; empty: boolean; error: string | null }>({
    busy: false,
    empty: false,
    error: null,
  })

  // Respostas que chegam depois de sair da tela (ou do puzzle) são ignoradas.
  const resultTitle = useRef<HTMLHeadingElement>(null)
  const alive = useRef(true)
  useEffect(() => {
    alive.current = true
    return () => {
      alive.current = false
    }
  }, [])

  // Ao terminar, o teclado vai para o resultado (o botão que tinha o foco sai da tela).
  const done = finished !== null
  useEffect(() => {
    if (done) resultTitle.current?.focus()
  }, [done])

  const line = useMemo(
    () => (finished ? (finished.line?.length ? finished.line : finished.solution ? [finished.solution] : []) : []),
    [finished],
  )
  const positions = useMemo(() => lineFens(puzzle.fen, line), [puzzle.fen, line])
  const lastStep = positions.length - 1

  async function send(body: { move: string } | { give_up: true }, optimistic?: string | null) {
    if (busy || finished) return
    setBusy(true)
    setError(null)
    setWrong(null)
    setPreview(optimistic ?? null)
    try {
      const result = await attemptPuzzle(puzzle.id, { ...body, today })
      if (!alive.current) return
      setPreview(null)
      setProgress(result.progress)
      if (result.solution) {
        setFinished(result)
        const fens = lineFens(puzzle.fen, result.line?.length ? result.line : [result.solution])
        setStep(result.gave_up ? 0 : Math.min(1, fens.length - 1))
      } else if ('move' in body) {
        setWrongCount((n) => n + 1)
        setWrong({
          san: sanOf(puzzle.fen, body.move) ?? body.move,
          dueOn: result.counted ? result.progress.due_on : null,
        })
      }
    } catch (failure) {
      if (!alive.current) return
      setPreview(null)
      setError(toApiError(failure).message)
    } finally {
      if (alive.current) setBusy(false)
    }
  }

  const play = (uci: string) => send({ move: uci }, fenAfter(puzzle.fen, uci))

  async function openNext() {
    setNext({ busy: true, empty: false, error: null })
    try {
      const queue = await getTrainingQueue({ limit: 2, today })
      if (!alive.current) return
      const other = queue.items.find((item) => item.id !== puzzle.id)
      if (other) onOpen(other.id)
      else setNext({ busy: false, empty: true, error: null })
    } catch (failure) {
      if (alive.current) setNext({ busy: false, empty: false, error: toApiError(failure).message })
    }
  }

  // O que o tabuleiro mostra.
  const solved = finished !== null
  const fen = solved ? positions[step] : (preview ?? puzzle.fen)
  const playedStep = solved && step > 0 ? line[step - 1] : null
  // O último lance do adversário aparece na posição do puzzle; depois, o lance da linha em exibição.
  const highlightMove = playedStep ?? (preview ? null : puzzle.last_move)
  const highlights: SquareHighlight[] = highlightMove
    ? Object.values(uciSquares(highlightMove.uci)).map((square) => ({ square, tone: 'move' as const }))
    : []
  const arrow = solved && step === 0 && finished.solution ? uciSquares(finished.solution.uci) : undefined
  const boardLabel = solved
    ? step === 0
      ? 'Posição do puzzle'
      : `Posição depois de ${line[step - 1]?.san}`
    : `Puzzle: você joga de ${COLOR_NAME[puzzle.color]}`

  // `last_on` é o último dia com tentativa contada: hoje, só a primeira tentativa vale.
  const countsToday = progress?.last_on !== today
  const orientationName = COLOR_NAME[puzzle.color]
  const legal = useMemo(() => legalMoves(puzzle.fen), [puzzle.fen])

  return (
    <>
      <title>Puzzle · Treino · Treinador</title>
      <header className="page-header">
        <div>
          <h1>Qual é o melhor lance?</h1>
          <p className="page-subtitle">
            Você joga de {orientationName}
            {puzzle.move_number !== null && ` no lance ${puzzle.move_number}`}.
          </p>
        </div>
      </header>

      <div className="game-layout">
        <div className="card game-board">
          <Board
            fen={fen}
            orientation={puzzle.color}
            highlights={highlights}
            arrow={arrow}
            label={boardLabel}
            onMove={solved ? undefined : (uci) => void play(uci)}
          />
          <div className="board-caption">
            <span>{boardLabel}</span>
            {solved && lastStep > 0 && (
              <span className="line-stepper">
                <button
                  type="button"
                  className="button button-secondary"
                  onClick={() => setStep((n) => Math.max(0, n - 1))}
                  disabled={step === 0}
                >
                  Lance anterior
                </button>
                <button
                  type="button"
                  className="button button-secondary"
                  onClick={() => setStep((n) => Math.min(lastStep, n + 1))}
                  disabled={step === lastStep}
                >
                  Próximo lance
                </button>
              </span>
            )}
          </div>
        </div>

        <div className="game-side">
          <Card title={solved ? 'Resultado' : 'Sua vez'}>
            <p className="muted">{progressText(progress, today)}</p>
            {puzzle.progress?.last_on === today && !solved && (
              <p className="support">
                Você já treinou este puzzle hoje: uma nova tentativa não muda a caixa nem o agendamento.
              </p>
            )}
            {puzzle.locked && (
              <p className="support">
                Este puzzle ainda não foi liberado na trilha, mas você pode treinar mesmo assim.
              </p>
            )}

            <div role="status" aria-live="polite" className="puzzle-feedback">
              {busy && <p>Conferindo o lance…</p>}
              {wrong && !busy && !solved && <WrongMessage wrong={wrong} today={today} />}
              {solved && <FinishedMessage result={finished} today={today} />}
            </div>
            {error && (
              <p className="text-danger" role="alert">
                {error}
              </p>
            )}

            {!solved && (
              <>
                <p className="support">
                  Mova uma peça no tabuleiro (arraste, ou clique na peça e na casa) ou escolha o lance na
                  lista.
                  {wrongCount > 0 && ` Tentativas erradas: ${wrongCount}.`}
                </p>
                <KeyboardMove legal={legal} busy={busy} onPlay={play} />
                <button
                  type="button"
                  className="button button-secondary"
                  onClick={() => void send({ give_up: true })}
                  aria-disabled={busy}
                >
                  {countsToday ? 'Ver solução (conta como erro)' : 'Ver solução'}
                </button>
              </>
            )}
          </Card>

          {solved && finished.solution && (
            <Card title="A solução" headingRef={resultTitle}>
              <p>
                Melhor lance: <strong>{finished.solution.san}</strong>
              </p>
              {line.length > 1 && (
                <p>
                  Linha do motor:{' '}
                  <span className="line-text">{lineText(line, puzzle.color, puzzle.move_number)}</span>
                </p>
              )}
              {finished.mistake && (
                <p className="muted">
                  Na partida você jogou <strong>{finished.mistake.san}</strong>
                  {puzzle.loss !== null &&
                    `, que custou ${formatNumber(puzzle.loss)} pontos de chance de vitória`}
                  {puzzle.classification && ` (${CLASSIFICATIONS[puzzle.classification].label.toLowerCase()})`}.
                </p>
              )}
              <p>
                <span className="badge">{THEME_LABEL[puzzle.theme]}</span>{' '}
                <span className="badge badge-neutral">{PHASE_LABEL[puzzle.phase]}</span>
              </p>
              <p className="support">{THEME_HINT[puzzle.theme]}</p>
              {puzzle.opening && (
                <p className="support">
                  Abertura: {puzzle.opening.name}
                  {puzzle.opening.in_theory ? ' (ainda na teoria)' : ''}.
                </p>
              )}
              {game && puzzle.game_id !== null && puzzle.ply !== null && (
                <p className="support">
                  Partida contra {game.opponent} em {formatDateTime(game.end_time)}:{' '}
                  {RESULT_LABEL[game.result].toLowerCase()}.
                </p>
              )}
              <div className="board-actions">
                {game && puzzle.game_id !== null && puzzle.ply !== null && (
                  <Link className="button button-secondary" to={`/partidas/${puzzle.game_id}?ply=${puzzle.ply}`}>
                    Ver na partida
                  </Link>
                )}
                <button type="button" className="button" onClick={() => void openNext()} disabled={next.busy}>
                  Próximo puzzle da fila
                </button>
              </div>
              <div role="status">
                {next.empty && <p>Você terminou a fila de hoje. Volte amanhã ou escolha uma trilha no mapa.</p>}
              </div>
              {next.error && (
                <p className="text-danger" role="alert">
                  {next.error}
                </p>
              )}
            </Card>
          )}
        </div>
      </div>
    </>
  )
}

function WrongMessage({ wrong, today }: { wrong: Wrong; today: string }) {
  return (
    <p>
      <strong>{wrong.san}</strong> não é o melhor lance. Tente de novo.
      {wrong.dueOn && ` Este erro foi registrado: o puzzle volta ${relativeDay(wrong.dueOn, today)}.`}
    </p>
  )
}

function FinishedMessage({ result, today }: { result: PuzzleAttempt; today: string }) {
  const when = result.progress.due_on <= today ? 'hoje' : relativeDay(result.progress.due_on, today)
  if (result.gave_up) {
    return (
      <p>
        <strong>Solução revelada.</strong>{' '}
        {result.counted
          ? `Conta como erro: o puzzle volta ${when}.`
          : 'A primeira tentativa de hoje já valeu; o agendamento não mudou.'}
      </p>
    )
  }
  return (
    <p>
      <strong>Acertou!</strong>{' '}
      {result.counted
        ? `Foi de primeira: o puzzle vai para a caixa ${result.progress.box} e volta ${when}.`
        : 'Esta não foi a primeira tentativa de hoje, então o agendamento não mudou.'}
    </p>
  )
}

/** Alternativa ao tabuleiro para quem usa teclado: escolhe o lance e confirma (não envia ao escolher). */
function KeyboardMove({
  legal,
  busy,
  onPlay,
}: {
  legal: MoveRef[]
  busy: boolean
  onPlay: (uci: string) => void
}) {
  const [uci, setUci] = useState('')

  function submit(event: FormEvent) {
    event.preventDefault()
    if (!uci || busy) return
    onPlay(uci)
    setUci('')
  }

  return (
    <form className="other-move" onSubmit={submit}>
      <label className="field">
        Seu lance
        <select value={uci} onChange={(e) => setUci(e.target.value)}>
          <option value="">Escolha…</option>
          {legal.map((move) => (
            <option key={move.uci} value={move.uci}>
              {move.san}
            </option>
          ))}
        </select>
      </label>
      {/* aria-disabled, não disabled: o botão não pode sumir do foco do teclado ao enviar. */}
      <button type="submit" className="button" aria-disabled={!uci || busy}>
        Jogar este lance
      </button>
    </form>
  )
}
