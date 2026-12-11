import type { Color, Evaluation, GameMove } from '../api/types'
import { moveClassOf } from '../classes'
import { notation } from '../chess'
import { flipEval, formatEval } from '../evaluation'
import { arrowSpokenText, moveSentences, type ArrowLegend } from '../moveText'
import { ClassificationMark } from './ClassificationMark'

interface MoveCardProps {
  move: GameMove | undefined
  analyzed: boolean
  userColor: Color
  shownEval: Evaluation | null
  arrows: ArrowLegend
  showingBest: boolean
  onShowBest: () => void
}

export function MoveCard({ move, analyzed, userColor, shownEval, arrows, showingBest, onShowBest }: MoveCardProps) {
  if (!move) return <p className="muted">Posição inicial. Avance para ver os lances.</p>

  const raw = shownEval ?? { cp: null, mate: null }
  const chip = shownEval ? formatEval(userColor === 'white' ? raw : flipEval(raw)) : null
  const sentences = analyzed ? moveSentences(move) : []
  const canShowBest = analyzed && move.best !== null && move.best.uci !== move.uci
  const spoken = analyzed ? arrowSpokenText(move, arrows) : null
  const when = showingBest ? 'antes' : 'depois'

  return (
    <div className="stack move-card">
      <div className="move-card-head">
        <strong className="move-card-san">{notation(move)}</strong>
        {moveClassOf(move) && <ClassificationMark classification={moveClassOf(move)!} showLabel />}
        {chip && (
          <span className="eval-chip" title={`Avaliação do motor ${when} do lance, do seu ponto de vista`}>
            <span className="visually-hidden">{`Avaliação do motor ${when} do lance, do seu ponto de vista: `}</span>
            {chip}
            <span className="eval-chip-when" aria-hidden="true">
              {when}
            </span>
          </span>
        )}
      </div>
      <p className="support">{move.by_user ? 'Você jogou este lance.' : 'O adversário jogou este lance.'}</p>
      {sentences.map((sentence) => (
        <p key={sentence}>{sentence}</p>
      ))}
      {spoken && <p className="visually-hidden">{spoken}</p>}
      <div className="move-card-actions">
        {canShowBest && !showingBest && (
          <button type="button" className="button button-secondary" onClick={onShowBest}>
            Ver o melhor lance
          </button>
        )}
        <button
          type="button"
          className="button button-secondary"
          aria-disabled="true"
          aria-describedby="explain-note"
        >
          Explicar
        </button>
      </div>
      <p id="explain-note" className="support">
        A explicação escrita do lance ainda não está disponível.
      </p>
    </div>
  )
}
