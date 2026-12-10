import { useEffect, useMemo, useRef, useState } from 'react'
import type { Color } from '../../api/types'
import { COLOR_NAME, uciSquares } from '../../chess'
import { Board, type SquareHighlight } from '../Board'
import { Card } from '../Card'
import { Clock } from '../Clock'
import { EvalBar } from '../EvalBar'
import { GameResultBanner } from '../GameResultBanner'
import { MovePicker } from '../MovePicker'
import { Notice } from '../Notice'
import { legalMoves } from '../../openingParams'
import { isAbort, type BotEvaluation, type BotPlayer, type BotRequest } from '../../play/bot'
import { afterMove, flagged, remaining, startClock, stopClock, type ClockState } from '../../play/gameClock'
import type { ClockSpec } from '../../play/params'
import { levelLabel } from '../../play/params'
import { opposite, replay, START_FEN, timeoutEnd, toPgn, type GameEnd } from '../../play/rules'
import { PgnExport } from './PgnExport'
import { PlyList } from './PlyList'
import type { BotLevel } from '../../play/bot'

export interface GameConfig {
  /** Muda a cada partida: com a chave nova, tudo (relógio, pedidos ao bot) recomeça. */
  id: number
  userColor: Color
  level: BotLevel
  clock: ClockSpec | null
  training: { undo: boolean; hint: boolean; eval: boolean }
}

interface Props {
  config: GameConfig
  bot: BotPlayer
  /** Volta ao preparo. */
  onNewGame: () => void
}

const TICK_MS = 100

/** Partida contra o bot: relógio, lances, desistir, empate e fim de partida. Nada é gravado. */
export function BotGame({ config, bot, onNewGame }: Props) {
  const { userColor, level, training } = config
  const botColor = opposite(userColor)

  const [moves, setMoves] = useState<string[]>([])
  const [manualEnd, setManualEnd] = useState<GameEnd | null>(null)
  const [clock, setClock] = useState<ClockState | null>(() =>
    config.clock ? startClock(config.clock.minutes, config.clock.increment, Date.now()) : null,
  )
  const [now, setNow] = useState(() => Date.now())
  const [thinking, setThinking] = useState(false)
  const [botError, setBotError] = useState<string | null>(null)
  const [retry, setRetry] = useState(0)
  const [confirmResign, setConfirmResign] = useState(false)
  const [drawState, setDrawState] = useState<'idle' | 'asking' | 'refused'>('idle')
  const [hint, setHint] = useState<{ uci: string; san: string } | null>(null)
  const [evaluation, setEvaluation] = useState<{ status: 'pending' | 'ready' | 'unavailable'; value?: BotEvaluation }>({ status: 'pending' })
  const [hintBusy, setHintBusy] = useState(false)

  const game = useMemo(() => replay(START_FEN, moves), [moves])
  const end = manualEnd ?? game.end
  const userTurn = game.turn === userColor
  const canMove = !end && userTurn && !thinking
  const legal = useMemo(() => (canMove ? legalMoves(game.fen) : []), [canMove, game.fen])
  const movesRef = useRef(moves)
  movesRef.current = moves
  const clockRef = useRef(clock)
  clockRef.current = clock
  const heading = useRef<HTMLHeadingElement>(null)

  const request = (color: Color): BotRequest => {
    const c = clockRef.current
    const left = c ? remaining(c, Date.now()) : null
    return {
      moves: movesRef.current,
      startFen: START_FEN,
      level,
      color,
      ...(c && left ? { clock: { whiteMs: left.white, blackMs: left.black, incrementMs: c.incrementMs } } : {}),
    }
  }

  function applyMove(uci: string, mover: Color) {
    const current = Date.now()
    const loser = clockRef.current ? flagged(clockRef.current, current) : null
    if (loser) {
      setManualEnd(timeoutEnd(replay(START_FEN, movesRef.current).fen, loser))
      return
    }
    const played = movesRef.current.length + 1
    setMoves((list) => [...list, uci])
    setClock((state) => (state ? afterMove(state, mover, current, played) : state))
    setHint(null)
    setDrawState('idle')
    setConfirmResign(false)
  }

  // O relógio anda sozinho; quem estoura o tempo perde (ou empata, sem material de mate do outro lado).
  useEffect(() => {
    if (!clock?.running || end) return
    const timer = setInterval(() => {
      const current = Date.now()
      setNow(current)
      const loser = flagged(clockRef.current!, current)
      if (loser) {
        setManualEnd(timeoutEnd(replay(START_FEN, movesRef.current).fen, loser))
      }
    }, TICK_MS)
    return () => clearInterval(timer)
  }, [clock?.running, end])

  // Partida acabou: o relógio para e o foco vai ao resultado.
  const ended = end !== null
  useEffect(() => {
    if (!ended) return
    setClock((current) => (current?.running ? stopClock(current, Date.now()) : current))
    setThinking(false)
    heading.current?.focus()
  }, [ended])

  // A vez do bot: pede o lance e só aplica se nada mudou (nova partida, desistência, desfazer, saída).
  useEffect(() => {
    if (end || game.turn !== botColor) return
    const controller = new AbortController()
    setThinking(true)
    setBotError(null)
    bot
      .requestMove(request(botColor), controller.signal)
      .then((reply) => {
        if (controller.signal.aborted) return
        // O lance precisa ser legal na posição de agora.
        const next = replay(START_FEN, [...movesRef.current, reply.uci])
        if (next.invalidAt !== null) throw new Error('O bot respondeu um lance ilegal.')
        setThinking(false)
        applyMove(reply.uci, botColor)
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted || isAbort(error)) return
        setThinking(false)
        setBotError(error instanceof Error ? error.message : 'O bot não respondeu.')
      })
    return () => {
      controller.abort()
      setThinking(false)
    }
    // `request` lê refs; refazer o pedido só quando a vez, o fim ou o "tentar de novo" mudam.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [moves.length, end, botColor, bot, retry])

  // Avaliação (opção de treino): do ponto de vista das brancas, pedida a cada posição.
  useEffect(() => {
    if (!training.eval || !bot.capabilities.eval || !bot.evaluate) return
    const controller = new AbortController()
    setEvaluation({ status: 'pending' })
    bot
      .evaluate(request(userColor), controller.signal)
      .then((value) => !controller.signal.aborted && setEvaluation({ status: 'ready', value }))
      .catch((error: unknown) => {
        if (!controller.signal.aborted && !isAbort(error)) setEvaluation({ status: 'unavailable' })
      })
    return () => controller.abort()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [moves.length, training.eval, bot])

  // Proposta de empate: o bot responde pela interface; a resposta atrasada não vale depois de qualquer mudança.
  const drawController = useRef<AbortController | null>(null)
  useEffect(() => () => drawController.current?.abort(), [])
  useEffect(() => {
    drawController.current?.abort()
    drawController.current = null
    setDrawState((state) => (state === 'asking' ? 'idle' : state))
  }, [moves.length, ended])

  function offerDraw() {
    if (end || !userTurn || drawState === 'asking') return
    const controller = new AbortController()
    drawController.current = controller
    setDrawState('asking')
    bot
      .offerDraw(request(botColor), controller.signal)
      .then((answer) => {
        if (controller.signal.aborted) return
        if (answer.accepted) setManualEnd({ reason: 'agreement', winner: null })
        else setDrawState('refused')
      })
      .catch((error: unknown) => {
        if (!controller.signal.aborted && !isAbort(error)) setDrawState('refused')
      })
  }

  function resign() {
    if (end) return
    setManualEnd({ reason: 'resignation', winner: botColor })
  }

  function undo() {
    if (end || moves.length === 0) return
    // Volta para a sua vez: se o bot ainda pensa, só o seu último lance sai; senão, o dele e o seu.
    const remove = userTurn ? 2 : 1
    if (moves.length < remove) return
    setMoves((current) => current.slice(0, current.length - remove))
    const kept = moves.length - remove
    setClock((current) =>
      current ? { ...stopClock(current, Date.now()), running: kept >= 2 ? userColor : null, since: Date.now() } : current,
    )
    setHint(null)
  }

  const hintController = useRef<AbortController | null>(null)
  useEffect(() => () => hintController.current?.abort(), [])
  useEffect(() => {
    hintController.current?.abort()
    hintController.current = null
    setHintBusy(false)
  }, [moves.length, ended])

  async function askHint() {
    if (end || !userTurn || !bot.hint || hintBusy) return
    const controller = new AbortController()
    hintController.current = controller
    setHintBusy(true)
    try {
      const { uci } = await bot.hint(request(userColor), controller.signal)
      if (controller.signal.aborted) return
      const san = replay(START_FEN, [...movesRef.current, uci]).plies.at(-1)?.san
      if (san) setHint({ uci, san })
    } catch {
      if (!controller.signal.aborted) setHint(null)
    } finally {
      if (!controller.signal.aborted) setHintBusy(false)
    }
  }

  const left = clock ? remaining(clock, clock.running ? now : Date.now()) : null
  const last = game.plies.at(-1)
  const highlights: SquareHighlight[] = [
    ...(last ? Object.values(uciSquares(last.uci)).map((square): SquareHighlight => ({ square, tone: 'move' })) : []),
    ...(hint ? Object.values(uciSquares(hint.uci)).map((square): SquareHighlight => ({ square, tone: 'error' })) : []),
  ]
  const outcome = end ? (end.winner === null ? 'draw' : end.winner === userColor ? 'win' : 'loss') : null
  const pgn = useMemo(
    () =>
      toPgn(START_FEN, moves, {
        end,
        white: userColor === 'white' ? 'Você' : levelLabel(level),
        black: userColor === 'black' ? 'Você' : levelLabel(level),
        event: 'Partida contra o bot (treino)',
      }),
    [moves, end, userColor, level],
  )

  const status = end
    ? 'Partida encerrada.'
    : thinking
      ? 'O bot está pensando…'
      : userTurn
        ? `Sua vez (${COLOR_NAME[userColor]}).`
        : `Vez do bot (${COLOR_NAME[botColor]}).`

  const clockView = (color: Color, label: string) =>
    left && <Clock ms={left[color === 'white' ? 'white' : 'black']} label={label} active={clock?.running === color} />

  return (
    <div className="game-layout">
      <div className="card game-board">
        {clockView(botColor, `Bot (${levelLabel(level)})`)}
        <div className="board-with-eval">
          {training.eval && bot.capabilities.eval && (
            <EvalBar
              orientation={userColor}
              status={evaluation.status}
              cp={evaluation.value?.cp}
              mate={evaluation.value?.mate}
              winPct={evaluation.value?.winPct}
            />
          )}
          <div className="board-slot">
            <Board
              fen={game.fen}
              orientation={userColor}
              highlights={highlights}
              label={last ? `Posição depois de ${last.san}` : 'Posição inicial'}
              onMove={canMove ? (uci) => applyMove(uci, userColor) : undefined}
            />
          </div>
        </div>
        {clockView(userColor, 'Você')}
        {!end && <MovePicker legal={legal} blocked={!canMove} onPlay={(uci) => applyMove(uci, userColor)} />}
        <p className="board-caption" role="status" aria-live="polite">
          {status}
        </p>
        {clock && !clock.running && !end && (
          <p className="support">O relógio começa após o primeiro lance de cada lado.</p>
        )}
        {hint && <p className="support">Dica: {hint.san}.</p>}
        {botError && (
          <Notice title="O bot não respondeu" tone="danger">
            <p>{botError}</p>
            <button type="button" className="button button-secondary" onClick={() => setRetry((n) => n + 1)}>
              Tentar de novo
            </button>
          </Notice>
        )}
      </div>

      <div className="game-side">
        {end && outcome && (
          <GameResultBanner outcome={outcome} reason={end.reason} headingRef={heading}>
            <button type="button" className="button" onClick={onNewGame}>
              Nova partida
            </button>
            <button type="button" className="button button-secondary" aria-disabled="true">
              Revisar partida: em breve
            </button>
          </GameResultBanner>
        )}
        <Card title="Partida">
          <div className="controls controls-errors" role="group" aria-label="Ações da partida">
            {confirmResign && !end ? (
              <>
                <button type="button" className="button" onClick={resign}>
                  Confirmar desistência
                </button>
                <button type="button" className="button button-secondary" onClick={() => setConfirmResign(false)}>
                  Continuar jogando
                </button>
              </>
            ) : (
              <button type="button" className="button button-secondary" aria-disabled={Boolean(end)} onClick={() => !end && setConfirmResign(true)}>
                Desistir
              </button>
            )}
            <button
              type="button"
              className="button button-secondary"
              aria-disabled={Boolean(end) || !userTurn || drawState === 'asking'}
              onClick={offerDraw}
            >
              {drawState === 'asking' ? 'Esperando o bot…' : 'Propor empate'}
            </button>
            {training.undo && bot.capabilities.undo && (
              <button
                type="button"
                className="button button-secondary"
                aria-disabled={Boolean(end) || moves.length === 0 || (userTurn && moves.length < 2)}
                onClick={undo}
              >
                Desfazer lance
              </button>
            )}
            {training.hint && bot.capabilities.hint && bot.hint && (
              <button
                type="button"
                className="button button-secondary"
                aria-disabled={Boolean(end) || !userTurn || hintBusy}
                onClick={() => void askHint()}
              >
                Pedir dica
              </button>
            )}
          </div>
          {drawState === 'refused' && (
            <p className="support" role="status">
              O bot recusou o empate.
            </p>
          )}
          <p className="support">Partida de treino: nada é gravado nem entra nas estatísticas.</p>
        </Card>
        <Card title="Lances">
          <PlyList plies={game.plies} startNumber={1} startBlack={false} cursor={game.plies.length} />
          <PgnExport pgn={pgn} />
        </Card>
      </div>
    </div>
  )
}
