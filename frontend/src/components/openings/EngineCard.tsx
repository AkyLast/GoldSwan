import { useRef } from 'react'
import type { BestMove, EvalRules, MoveEvalItem, PositionEval } from '../../api/types'
import type { TreeEvalPhase } from '../../hooks/useTreeEval'
import { ENGINE_FAILED, ENGINE_GAVE_UP, ENGINE_NOT_ASKED, evalText, formatPoints, formatWinPct, lossSeal, moveSeal, type MoveSeal } from '../../treeEval'
import { plyNotation } from '../../openingParams'
import { Card } from '../Card'

interface EngineCardProps {
  position: PositionEval | null
  phase: TreeEvalPhase
  /** Meio-lance dos lances desta posição. */
  ply: number
  userToMove: boolean
  onRetry: () => void
  onPlay?: (uci: string) => void
  onFocusMove?: (uci: string | null) => void
}

/** "O que o motor acha": a mensagem do back sem motor, os melhores lances ou o estado de espera. */
export function EngineCard({ position, phase, ply, userToMove, onRetry, onPlay, onFocusMove }: EngineCardProps) {
  const gaveUp = phase === 'gave-up' || phase === 'error'
  const heading = useRef<HTMLHeadingElement>(null)
  // O botão some ao ser usado: o foco segue para o título do cartão, onde a resposta vai aparecer.
  const retry = () => {
    heading.current?.focus()
    onRetry()
  }
  const retryButton = (
    <div>
      <button type="button" className="button button-secondary" onClick={retry}>
        Tentar de novo
      </button>
    </div>
  )
  return (
    <Card title="O que o motor acha" headingRef={heading}>
      {position?.status === 'unavailable' ? (
        <p role="status">{position.message}</p>
      ) : position?.status === 'ready' ? (
        <>
          <Ready position={position} ply={ply} userToMove={userToMove} onPlay={onPlay} onFocusMove={onFocusMove} />
          {gaveUp && (
            <>
              <p role="status">
                {phase === 'error'
                  ? 'Não foi possível consultar o motor para todos os lances. A árvore continua funcionando.'
                  : 'O motor não respondeu a todos os lances. A árvore continua funcionando.'}
              </p>
              {retryButton}
            </>
          )}
        </>
      ) : gaveUp ? (
        <>
          <p role="status">{phase === 'error' ? ENGINE_FAILED : ENGINE_GAVE_UP}</p>
          {retryButton}
        </>
      ) : (
        <Waiting />
      )}
    </Card>
  )
}

/** Reserva a altura dos três lances: nada pula quando o motor responde. */
function Waiting() {
  return (
    <div className="engine-waiting" role="status">
      <span className="visually-hidden">Calculando os melhores lances…</span>
      <span aria-hidden="true">Calculando…</span>
      <ul className="engine-list engine-list-skeleton" aria-hidden="true">
        <li />
        <li />
        <li />
      </ul>
    </div>
  )
}

function Ready({
  position,
  ply,
  userToMove,
  onPlay,
  onFocusMove,
}: {
  position: Extract<PositionEval, { status: 'ready' }>
  ply: number
  userToMove: boolean
  onPlay?: (uci: string) => void
  onFocusMove?: (uci: string | null) => void
}) {
  const { terminal, best_moves: moves } = position
  if (terminal) {
    const text = evalText(position)
    return <p>{text.spoken.charAt(0).toUpperCase() + text.spoken.slice(1)}.</p>
  }
  if (moves.length === 0) return <p className="muted">O motor não indicou lances para esta posição.</p>
  return (
    <>
      <p className="support">
        {userToMove ? 'Seus melhores lances' : 'Os melhores lances do adversário'}, com a sua chance de vitória
        depois de cada um.
      </p>
      <ol className="engine-list" aria-label="Melhores lances do motor">
        {moves.map((move) => (
          <BestMoveRow
            key={move.uci}
            move={move}
            ply={ply}
            userToMove={userToMove}
            rules={position.rules}
            onPlay={onPlay}
            onFocusMove={onFocusMove}
          />
        ))}
      </ol>
    </>
  )
}

function BestMoveRow({
  move,
  ply,
  userToMove,
  rules,
  onPlay,
  onFocusMove,
}: {
  move: BestMove
  ply: number
  userToMove: boolean
  rules: EvalRules
  onPlay?: (uci: string) => void
  onFocusMove?: (uci: string | null) => void
}) {
  const text = plyNotation(ply, move.san)
  const result = evalText({ cp: move.cp, mate: move.mate, win_pct: move.win_pct, terminal: null })
  const seal = lossSeal(move.loss, move.best, userToMove, rules)
  return (
    <li
      className="engine-row"
      title={`Perda em relação ao melhor lance: ${formatPoints(move.loss)}`}
      {...focusHandlers(move.uci, onFocusMove)}
    >
      <button
        type="button"
        className="button button-secondary engine-move"
        onClick={() => onPlay?.(move.uci)}
        disabled={!onPlay}
        title="Ver a posição depois deste lance"
      >
        {text}
      </button>
      <span className="engine-chance">
        <span className="visually-hidden">Chance de vitória depois do lance: </span>
        {formatWinPct(move.win_pct)}
        {result.value && <span className="support"> ({result.value})</span>}
      </span>
      {seal && <SealBadge seal={seal} />}
    </li>
  )
}

export function focusHandlers(uci: string, onFocusMove?: (uci: string | null) => void) {
  return {
    onMouseEnter: () => onFocusMove?.(uci),
    onMouseLeave: () => onFocusMove?.(null),
    onFocus: () => onFocusMove?.(uci),
    onBlur: () => onFocusMove?.(null),
  }
}

const SEAL_GLYPH = { best: '★ ', loss: '▼ ', 'opponent-loss': '▲ ' } as const

/** O selo com símbolo e texto: nunca só cor. */
function SealBadge({ seal }: { seal: MoveSeal }) {
  return (
    <span className={`badge eval-seal eval-seal-${seal.kind}`}>
      <span aria-hidden="true">{SEAL_GLYPH[seal.kind]}</span>
      {seal.text}
    </span>
  )
}

/** O conteúdo da célula "Motor" de um lance da tabela ou do cartão. */
export function MoveEvalContent({
  item,
  requested,
  rules,
  stalled = false,
}: {
  item: MoveEvalItem | undefined
  requested: boolean
  rules: EvalRules | null
  /** A tela desistiu de esperar o motor: o que ainda está pendente deixa de dizer "calculando". */
  stalled?: boolean
}) {
  if (!item) {
    if (!requested) return <NotAsked />
    return stalled ? <Stalled /> : <Pending />
  }
  const { eval: result } = item
  if (result.status === 'pending') return stalled ? <Stalled /> : <Pending />
  if (result.status === 'unavailable') {
    return (
      <span className="eval-value" title={result.message}>
        <span aria-hidden="true">—</span>
        <span className="visually-hidden">Sem avaliação do motor</span>
      </span>
    )
  }
  const text = evalText(result)
  const seal = moveSeal(item, rules)
  const shown = text.value ?? (result.terminal === 'checkmate' ? 'Mate' : 'Empate')
  const title = `Depois do lance: ${text.spoken}. Chance de vitória ${text.chance}.${
    result.loss === null ? '' : ` Perda de quem jogou: ${formatPoints(result.loss)}.`
  }`
  return (
    <>
      <span className="eval-value" title={title}>
        <span aria-hidden="true">{shown}</span>
        <span className="visually-hidden">
          Motor, depois do lance: {text.spoken}, chance de vitória {text.chance}
        </span>
      </span>
      {seal && <SealBadge seal={seal} />}
    </>
  )
}

function Pending() {
  return (
    <span className="eval-value eval-value-pending">
      <span aria-hidden="true">…</span>
      <span className="visually-hidden">Calculando a avaliação do motor</span>
    </span>
  )
}

function Stalled() {
  return (
    <span className="eval-value" title="O motor não respondeu">
      <span aria-hidden="true">—</span>
      <span className="visually-hidden">O motor não respondeu</span>
    </span>
  )
}

/** Linha sem avaliação porque o servidor só avalia 12 lances por vez: um traço discreto, nunca célula vazia. */
function NotAsked() {
  return (
    <span className="eval-value eval-value-none" title={ENGINE_NOT_ASKED}>
      <span aria-hidden="true">—</span>
      <span className="visually-hidden">{ENGINE_NOT_ASKED}</span>
    </span>
  )
}
