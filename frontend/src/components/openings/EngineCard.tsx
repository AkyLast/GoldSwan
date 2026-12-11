import type { BestMove, EvalRules, MoveEvalItem, PositionEval } from '../../api/types'
import type { TreeEvalPhase } from '../../hooks/useTreeEval'
import { bestMoveNote, evalText, ENGINE_GAVE_UP, formatWinPct, moveSeal } from '../../treeEval'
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
}

/** "O que o motor acha": a mensagem do back sem motor, os melhores lances ou o estado de espera. */
export function EngineCard({ position, phase, ply, userToMove, onRetry, onPlay }: EngineCardProps) {
  const gaveUp = phase === 'gave-up' || phase === 'error'
  return (
    <Card title="O que o motor acha">
      {position?.status === 'unavailable' ? (
        <p role="status">{position.message}</p>
      ) : position?.status === 'ready' ? (
        <Ready position={position} ply={ply} userToMove={userToMove} onPlay={onPlay} />
      ) : gaveUp ? (
        <>
          <p role="status">{ENGINE_GAVE_UP}</p>
          <div>
            <button type="button" className="button button-secondary" onClick={onRetry}>
              Tentar de novo
            </button>
          </div>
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
}: {
  position: Extract<PositionEval, { status: 'ready' }>
  ply: number
  userToMove: boolean
  onPlay?: (uci: string) => void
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
          <BestMoveRow key={move.uci} move={move} ply={ply} userToMove={userToMove} onPlay={onPlay} />
        ))}
      </ol>
    </>
  )
}

function BestMoveRow({
  move,
  ply,
  userToMove,
  onPlay,
}: {
  move: BestMove
  ply: number
  userToMove: boolean
  onPlay?: (uci: string) => void
}) {
  const text = plyNotation(ply, move.san)
  const result = evalText({ cp: move.cp, mate: move.mate, win_pct: move.win_pct, terminal: null })
  const note = bestMoveNote(move, userToMove)
  return (
    <li className="engine-row">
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
      {move.best && <span className="badge eval-seal eval-seal-best"><span aria-hidden="true">★ </span>Melhor do motor</span>}
      {note && <span className="support engine-note">{note}</span>}
    </li>
  )
}

/** O conteúdo da célula "Motor" de um lance da tabela ou do cartão. */
export function MoveEvalContent({
  item,
  requested,
  rules,
}: {
  item: MoveEvalItem | undefined
  requested: boolean
  rules: EvalRules | null
}) {
  if (!item) {
    return requested ? <Pending /> : null
  }
  const { eval: result } = item
  if (result.status === 'pending') return <Pending />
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
    result.loss === null ? '' : ` Perda de quem jogou: ${result.loss.toLocaleString('pt-BR', { minimumFractionDigits: 1 })} pontos.`
  }`
  return (
    <>
      <span className="eval-value" title={title}>
        <span aria-hidden="true">{shown}</span>
        <span className="visually-hidden">
          Motor, depois do lance: {text.spoken}, chance de vitória {text.chance}
        </span>
      </span>
      {seal && (
        <span className={`badge eval-seal eval-seal-${seal.kind}`}>
          <span aria-hidden="true">{seal.kind === 'best' ? '★ ' : seal.kind === 'loss' ? '▼ ' : '▲ '}</span>
          {seal.text}
        </span>
      )}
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
