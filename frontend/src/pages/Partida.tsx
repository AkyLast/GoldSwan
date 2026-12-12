import { useCallback, useEffect, useState } from 'react'
import { Link, useLocation, useParams, useSearchParams } from 'react-router'
import type { GameDetail, GameMove } from '../api/types'
import {
  COLOR_NAME,
  RESULT_LABEL,
  TIME_CLASS_LABEL,
  errorSummary,
  notation,
  uciSquares,
} from '../chess'
import { Board, type BoardArrow, type SquareHighlight } from '../components/Board'
import { Card } from '../components/Card'
import { Disclosure } from '../components/Disclosure'
import { EvalBar } from '../components/EvalBar'
import { GameAccuracy, hasAccuracy } from '../components/GameAccuracy'
import { HealthNotices } from '../components/HealthNotices'
import { Icon, type IconName } from '../components/Icon'
import { useLayoutContext } from '../components/Layout'
import { MoveCard } from '../components/MoveCard'
import { parseReviewTab, ReviewTabs, type ReviewTab } from '../components/ReviewTabs'
import { SummaryPanel } from '../components/SummaryPanel'
import { MoveList } from '../components/MoveList'
import { MoveStrip } from '../components/MoveStrip'
import { Notice } from '../components/Notice'
import { Loading } from '../components/Loading'
import { PageHeader } from '../components/PageHeader'
import { ChartLegend, ChartList, WinChart } from '../components/WinChart'
import { formatDateTime } from '../format'
import { useGame } from '../hooks/useGame'
import { arrowLegendText } from '../moveText'
import { useShowArrows } from '../hooks/useShowArrows'
import { useShowClasses } from '../hooks/useShowClasses'
import { ERROR_CLASSES, isClassId, markClassOf, MARKED_CLASSES } from '../classes'

const OWN_KEYS = 'a[href], button, input, select, textarea, summary, [contenteditable]'
const SHORTCUT_AREAS = '.game-board, .chart, .move-list, .move-strip'

export function Partida() {
  const { id = '' } = useParams()
  // O id é um inteiro positivo: qualquer outra coisa nem chega à API (evita 422 à toa).
  if (!/^[1-9]\d{0,14}$/.test(id)) return <GameNotFound />
  // key: trocar de partida zera todo o estado.
  return <GamePage key={id} id={id} />
}

function GameNotFound() {
  return (
    <>
      <title>Partida · Treinador</title>
      <Link className="text-link" to="/partidas">
        ← Voltar para as partidas
      </Link>
      <PageHeader title="Partida" />
      <HealthNotices />
      <Notice title="Partida não encontrada">
        <p>Confira o endereço ou escolha uma partida na lista.</p>
      </Notice>
    </>
  )
}

function GamePage({ id }: { id: string }) {
  const { health } = useLayoutContext()
  const enabled = health.kind === 'ok' && Boolean(health.username)
  const game = useGame(id, enabled)
  const location = useLocation()
  // Volta para a lista com os mesmos filtros de onde veio.
  const listSearch = (location.state as { listSearch?: string } | null)?.listSearch ?? ''
  const back = (
    <Link className="text-link" to={{ pathname: '/partidas', search: listSearch }}>
      ← Voltar para as partidas
    </Link>
  )

  // invalid_parameter: o id da URL não é um número, então a partida não existe.
  const notFound =
    game.error?.code === 'game_not_found' || game.error?.code === 'invalid_parameter'

  if (!enabled || !game.data) {
    return (
      <>
        <title>Partida · Treinador</title>
        {back}
        <PageHeader title="Partida" />
        <HealthNotices loading="game" />
        {enabled && !game.error && <Loading label="Carregando a partida…" variant={new URLSearchParams(location.search).get('tab') === 'resumo' ? 'game-summary' : 'game'} />}
        {enabled && notFound && (
          <Notice title="Partida não encontrada">
            <p>Confira o endereço ou escolha uma partida na lista.</p>
          </Notice>
        )}
        {enabled && game.error && !notFound && (
          <Notice title="Não foi possível carregar a partida" tone="danger">
            <p>{game.error.message}</p>
            <button type="button" className="button button-secondary" onClick={game.reload}>
              Tentar de novo
            </button>
          </Notice>
        )}
      </>
    )
  }

  return (
    <>
      {back}
      <GameView
        detail={game.data}
        analysisMessage={game.analysisMessage}
        requesting={game.requesting}
        asked={game.asked}
        onAnalyze={game.analyze}
      />
    </>
  )
}

interface GameViewProps {
  detail: GameDetail
  analysisMessage: string | null
  requesting: boolean
  asked: boolean
  onAnalyze: () => void
}

function GameView({ detail, analysisMessage, requesting, asked, onAnalyze }: GameViewProps) {
  const { game, moves, engine } = detail
  const [params, setParams] = useSearchParams()
  const location = useLocation()
  const analyzed = game.analysis_status === 'done'

  const last = moves.length
  const wanted = Number(params.get('ply'))
  const ply = Number.isInteger(wanted) ? Math.min(last, Math.max(0, wanted)) : 0
  const move: GameMove | undefined = moves[ply - 1]

  // ?ply= fora do intervalo ou inválido: corrige o endereço, sem empilhar histórico.
  const rawPly = params.get('ply')
  const plyIsClean = rawPly === null ? ply === 0 : rawPly === String(ply) && ply > 0
  useEffect(() => {
    if (plyIsClean) return
    setParams(
      (current) => {
        const next = new URLSearchParams(current)
        if (ply) next.set('ply', String(ply))
        else next.delete('ply')
        return next
      },
      { replace: true, state: location.state },
    )
  }, [plyIsClean, ply, setParams, location.state])

  const goTo = useCallback(
    (target: number) => {
      const next = Math.min(last, Math.max(0, target))
      setParams(
        (current) => {
          const params = new URLSearchParams(current)
          if (next) params.set('ply', String(next))
          else params.delete('ply')
          return params
        },
        { replace: true, state: location.state },
      )
    },
    [last, setParams, location.state],
  )

  const tab = parseReviewTab(params.get('tab'))
  const rawTabs = params.getAll('tab')
  const tabIsClean = rawTabs.length === 0 || (rawTabs.length === 1 && rawTabs[0] === tab)
  useEffect(() => {
    if (tabIsClean) return
    setParams(
      (current) => {
        const next = new URLSearchParams(current)
        if (tab === 'lance') next.delete('tab')
        else next.set('tab', tab)
        return next
      },
      { replace: true, state: location.state },
    )
  }, [tabIsClean, tab, setParams, location.state])
  const changeTab = useCallback(
    (next: ReviewTab) => {
      setParams(
        (current) => {
          const params = new URLSearchParams(current)
          if (next === 'lance') params.delete('tab')
          else params.set('tab', next)
          return params
        },
        { replace: true, state: location.state },
      )
    },
    [setParams, location.state],
  )
  const pickMoment = (target: number) => {
    setParams(
      (current) => {
        const params = new URLSearchParams(current)
        params.delete('tab')
        params.set('ply', String(target))
        return params
      },
      { replace: true, state: location.state },
    )
    requestAnimationFrame(() => {
      document.querySelector<HTMLElement>('.move-strip-list [aria-current]')?.focus()
    })
  }

  const accuracyShown = analyzed && hasAccuracy(game.accuracy)
  const explainSearch = (() => {
    const next = new URLSearchParams(params)
    next.set('tab', 'resumo')
    return `?${next}`
  })()
  const focusSummaryTab = () => {
    requestAnimationFrame(() => {
      document.getElementById('review-tab-resumo')?.focus()
    })
  }

  const myErrors = moves.filter((m) => m.by_user && m.classification).map((m) => m.ply)
  const previousError = myErrors.filter((p) => p < ply).at(-1)
  const nextError = myErrors.find((p) => p > ply)

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (event.ctrlKey || event.metaKey || event.altKey) return
      // Link, botão ou campo fora do tabuleiro, do gráfico e da lista de lances fica com o teclado.
      const focused = event.target as Element
      if (focused.closest?.(OWN_KEYS) && !focused.closest(SHORTCUT_AREAS)) return
      let target: number | undefined
      if (event.key === 'ArrowLeft') target = event.shiftKey ? previousError : ply - 1
      else if (event.key === 'ArrowRight') target = event.shiftKey ? nextError : ply + 1
      else if (event.key === 'Home') target = 0
      else if (event.key === 'End') target = last
      else return
      event.preventDefault()
      if (target !== undefined) goTo(target)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [ply, last, previousError, nextError, goTo])

  const [beforeAt, setBeforeAt] = useState<number | null>(null)
  const [plyOfBefore, setPlyOfBefore] = useState(ply)
  if (plyOfBefore !== ply) {
    setPlyOfBefore(ply)
    setBeforeAt(null)
  }
  const showBefore = move !== undefined && beforeAt === ply

  const fen = !move
    ? (moves[0]?.fen_before ?? 'start')
    : showBefore
      ? move.fen_before
      : move.fen_after
  const shownEval = !analyzed ? null : move ? (showBefore ? move.eval_before : move.eval_after) : { cp: 0, mate: null }
  const serverChance = analyzed && move ? (showBefore ? move.win_chance_before : move.win_chance_after) : null
  const userChance =
    serverChance === null || !move ? serverChance : move.by_user ? serverChance : 100 - serverChance
  const barCp = shownEval && game.color === 'black' && shownEval.cp !== null ? -shownEval.cp : shownEval?.cp
  const barMate = shownEval && game.color === 'black' && shownEval.mate !== null ? -shownEval.mate : shownEval?.mate
  const [showClasses, setShowClasses] = useShowClasses()
  const [showArrows, setShowArrows] = useShowArrows()
  const classified = Boolean(move && markClassOf(move)) && showClasses
  const tone: SquareHighlight['tone'] = classified ? 'class' : move?.classification ? 'error' : 'move'
  const highlights: SquareHighlight[] = move
    ? Object.values(uciSquares(move.uci)).map((square) => ({
        square,
        tone,
        classification: classified ? (markClassOf(move) ?? undefined) : undefined,
      }))
    : []
  const bestArrow =
    showArrows && move?.best && showBefore && move.best.uci !== move.uci ? uciSquares(move.best.uci) : undefined
  const badArrows: BoardArrow[] =
    showArrows && move && showBefore && isClassId(move.classification) && ERROR_CLASSES.includes(move.classification)
      ? [{ ...uciSquares(move.uci), role: 'bad' }]
      : []
  const arrowsShown = { best: Boolean(bestArrow), bad: badArrows.length > 0 }
  const arrowLegend = arrowLegendText(arrowsShown)
  const badge =
    move && classified && markClassOf(move)
      ? { square: uciSquares(move.uci).to, classification: markClassOf(move)!, arriving: !showBefore }
      : undefined
  const boardLabel = !move
    ? 'Posição inicial'
    : `Posição ${showBefore ? 'antes' : 'depois'} de ${notation(move)}`
  const bestMoveOffered = analyzed && move?.best != null && move.best.uci !== move.uci

  const subtitle = [
    formatDateTime(game.end_time),
    `${RESULT_LABEL[game.result]} de ${COLOR_NAME[game.color]}`,
    TIME_CLASS_LABEL[game.time_class],
    game.opening_name,
  ].join(' · ')
  const rating = (value: number | null) => (value === null ? '' : ` (${value})`)

  return (
    <>
      <title>{`Partida contra ${game.opponent} · Treinador`}</title>
      <PageHeader
        title={`Contra ${game.opponent}`}
        subtitle={subtitle}
        action={
          game.url.startsWith('https://') && (
            <a className="button button-secondary" href={game.url} target="_blank" rel="noreferrer">
              Ver no Chess.com
              <span className="visually-hidden"> (abre em nova aba)</span>
            </a>
          )
        }
      />
      <div className="game-summary-line">
        <p className="muted">
          Você{rating(game.user_rating)} contra {game.opponent}
          {rating(game.opponent_rating)}.
          {engine && ` Analisada com ${engine.version}, profundidade ${engine.depth}.`}
          {game.errors && ` Seus erros: ${errorSummary(game.errors, detail.review)}.`}
          {accuracyShown && (
            <>
              {' '}
              <Link className="cell-link" to={{ search: explainSearch }} replace state={location.state} onClick={focusSummaryTab}>
                Como é calculada
                <span className="visually-hidden"> a precisão: abre a aba Resumo</span>
              </Link>
              .
            </>
          )}
        </p>
        {accuracyShown && <GameAccuracy accuracy={game.accuracy} />}
      </div>

      {!analyzed && (
        <AnalyzeNotice
          status={game.analysis_status}
          message={analysisMessage}
          requesting={requesting}
          asked={asked}
          onAnalyze={onAnalyze}
        />
      )}

      {last === 0 ? (
        <Notice title="Esta partida não tem lances" />
      ) : (
        <div className="game-layout">
          <div className="card game-board">
            <div className="board-with-eval">
              <EvalBar
                orientation={game.color}
                pov={game.color}
                status={userChance !== null || shownEval ? 'ready' : 'unavailable'}
                winPct={userChance}
                cp={barCp}
                mate={barMate}
              />
              <div className="board-slot">
                <Board
                  fen={fen}
                  orientation={game.color}
                  highlights={highlights}
                  arrow={bestArrow}
                  arrows={badArrows}
                  badge={badge}
                  label={boardLabel}
                />
              </div>
            </div>

            {analyzed && (
              <label className="choice">
                <input
                  type="checkbox"
                  checked={showClasses}
                  onChange={(event) => setShowClasses(event.target.checked)}
                />
                <span>Mostrar classes no tabuleiro</span>
              </label>
            )}
            {analyzed && (
              <label className="choice">
                <input type="checkbox" checked={showArrows} onChange={(event) => setShowArrows(event.target.checked)} />
                <span>Mostrar setas</span>
              </label>
            )}

            {arrowLegend && <p className="support board-legend">{arrowLegend}</p>}

            <div className="board-caption">
              <span>{boardLabel}</span>
              {move && (showBefore || !bestMoveOffered || tab !== 'lance') && (
                <button
                  type="button"
                  className="button button-secondary"
                  onClick={() => setBeforeAt(showBefore ? null : ply)}
                >
                  {showBefore ? 'Ver depois do lance' : bestMoveOffered ? 'Ver o melhor lance' : 'Ver antes do lance'}
                </button>
              )}
            </div>

            <MoveStrip moves={moves} selectedPly={ply} onSelect={goTo} />

            <div className="controls" role="group" aria-label="Navegação pelos lances">
              <NavButton label="Primeiro lance" icon="chevrons-left" onClick={() => goTo(0)} disabled={ply === 0} />
              <NavButton label="Lance anterior" icon="chevron-left" onClick={() => goTo(ply - 1)} disabled={ply === 0} />
              <NavButton label="Próximo lance" icon="chevron-right" onClick={() => goTo(ply + 1)} disabled={ply === last} />
              <NavButton label="Último lance" icon="chevrons-right" onClick={() => goTo(last)} disabled={ply === last} />
            </div>
            {analyzed && (
              <div className="controls controls-errors" role="group" aria-label="Navegação pelos seus erros">
                <button
                  type="button"
                  className="button button-secondary"
                  onClick={() => previousError !== undefined && goTo(previousError)}
                  disabled={previousError === undefined}
                >
                  Meu erro anterior
                </button>
                <button
                  type="button"
                  className="button button-secondary"
                  onClick={() => nextError !== undefined && goTo(nextError)}
                  disabled={nextError === undefined}
                >
                  Meu próximo erro
                </button>
              </div>
            )}
            <p className="support">
              Teclado: ← → mudam de lance, Home e End vão às pontas
              {analyzed && ', Shift com ← → pula entre os seus erros'}.
            </p>
          </div>

          <div className="game-side">
            <ReviewTabs tab={tab} onChange={changeTab} />

            {tab === 'resumo' && (
              <div role="tabpanel" id="review-panel-resumo" aria-labelledby="review-tab-resumo" className="stack">
                <SummaryPanel game={game} moves={moves} review={detail.review} accuracy={detail.game.accuracy} classRules={detail.class_rules} analyzed={analyzed} onPick={pickMoment} />
              </div>
            )}

            {tab === 'lance' && (
              <div role="tabpanel" id="review-panel-lance" aria-labelledby="review-tab-lance" className="game-side-panel">
            {analyzed && (
              <Card title="Sua chance de vitória">
                <WinChart moves={moves} selectedPly={ply} onSelect={goTo} />
                <ChartLegend classes={detail.review?.available ? MARKED_CLASSES : undefined} />
                <Disclosure summary="Ver o gráfico em lista" className="chart-list">
                  <ChartList moves={moves} selectedPly={ply} onSelect={goTo} />
                </Disclosure>
              </Card>
            )}

            <Card title="Lance atual">
              <div aria-live="polite">
                <MoveCard
                  move={move}
                  analyzed={analyzed}
                  userColor={game.color}
                  shownEval={shownEval}
                  arrows={arrowsShown}
                  showingBest={showBefore}
                  onShowBest={() => setBeforeAt(ply)}
                />
              </div>
            </Card>

            <Card title="Lances da partida">
              <Disclosure summary="Lista completa" className="full-list">
                <MoveList moves={moves} selectedPly={ply} onSelect={goTo} />
              </Disclosure>
            </Card>
              </div>
            )}
          </div>
        </div>
      )}
    </>
  )
}

function NavButton(props: { label: string; icon: IconName; onClick: () => void; disabled: boolean }) {
  return (
    <button
      type="button"
      className="button button-secondary"
      aria-label={props.label}
      title={props.label}
      onClick={props.onClick}
      disabled={props.disabled}
    >
      <Icon name={props.icon} size={20} />
    </button>
  )
}

function AnalyzeNotice({
  status,
  message,
  requesting,
  asked,
  onAnalyze,
}: {
  status: GameDetail['game']['analysis_status']
  message: string | null
  requesting: boolean
  asked: boolean
  onAnalyze: () => void
}) {
  const waiting = status === 'queued' || status === 'analyzing'
  // Numa fila grande a espera pode ser longa: dá para passar a partida para a frente.
  const canJumpQueue = status === 'queued' && !asked
  const title = {
    pending: 'Partida ainda não analisada',
    queued: 'Na fila de análise…',
    analyzing: 'Analisando esta partida…',
    failed: 'A análise desta partida falhou',
    done: '',
  }[status]

  return (
    <Notice title={title}>
      {waiting ? (
        <progress className="sync-progress" aria-label="Análise em andamento" />
      ) : (
        <p>Você pode ver os lances. A análise mostra os erros, o gráfico e o melhor lance.</p>
      )}
      {status === 'queued' && (
        <p>
          {asked
            ? 'Ela é a próxima da fila.'
            : 'Há outras partidas na frente. Você pode passar esta para o começo.'}
        </p>
      )}
      {message && <p className="text-danger">{message}</p>}
      {(!waiting || canJumpQueue) && (
        <button type="button" className="button" onClick={onAnalyze} disabled={requesting}>
          {requesting
            ? 'Pedindo…'
            : canJumpQueue
              ? 'Analisar esta partida agora'
              : 'Analisar esta partida'}
        </button>
      )}
    </Notice>
  )
}
