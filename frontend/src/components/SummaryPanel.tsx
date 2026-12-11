import { Link } from 'react-router'
import { getPuzzles } from '../api/client'
import type { GameDetail, GameItem, GameMove } from '../api/types'
import { classInfo, markClassOf } from '../classes'
import { notation } from '../chess'
import { formatCount } from '../format'
import { useResource } from '../hooks/useResource'
import { trainingLink } from '../training'
import { accuracySentence, classCounts, criticalMoments, openingSentence, phaseLosses } from '../summary'
import { Board } from './Board'
import { Card } from './Card'
import { ClassificationMark } from './ClassificationMark'

interface SummaryPanelProps {
  game: GameItem
  moves: GameMove[]
  review?: GameDetail['review']
  accuracy?: NonNullable<GameDetail['game']['accuracy']> | null
  classRules?: GameDetail['class_rules']
  analyzed: boolean
  onPick: (ply: number) => void
}

const oneDecimal = (value: number) => value.toLocaleString('pt-BR', { minimumFractionDigits: 1, maximumFractionDigits: 1 })

export function SummaryPanel({ game, moves, review, accuracy, classRules, analyzed, onPick }: SummaryPanelProps) {
  if (!analyzed) {
    return (
      <Card title="Resumo da partida">
        <p className="muted">Analise esta partida para ver o resumo: perdas por fase, contagem de lances e momentos críticos.</p>
      </Card>
    )
  }

  const losses = phaseLosses(moves)
  const highest = Math.max(...losses.map((item) => item.loss), 0)
  const counts = classCounts({ moves, review, class_rules: classRules })
  const moments = criticalMoments(moves)

  return (
    <div className="stack summary-panel">
      <Card title="Resumo da partida">
        <p>{openingSentence(game, moves)}</p>
        {accuracySentence(accuracy) && (
          <p className="support accuracy">
            <span>{accuracySentence(accuracy)}</span>{' '}
            <span className="accuracy-note">Média da precisão por lance (fórmula exponencial), informativo, não é rating.</span>
          </p>
        )}
      </Card>

      <Card title="Perda média por lance em cada fase">
        <ul className="phase-loss">
          {losses.map((item) => (
            <li key={item.phase}>
              <span className="phase-loss-label">{item.label}</span>
              <span className="phase-loss-bar" aria-hidden="true">
                <span style={{ width: highest > 0 ? `${(item.loss / highest) * 100}%` : '0%' }} />
              </span>
              <span className="phase-loss-value">
                {item.moves === 0
                  ? 'sem lances'
                  : `${oneDecimal(item.loss)} pontos por lance (${formatCount(item.moves, 'lance', 'lances')})`}
              </span>
            </li>
          ))}
        </ul>
        <p className="support">Média de pontos de chance de vitória perdidos em cada lance seu, por fase.</p>
      </Card>

      <Card title="Lances por classe">
        <table className="data-table class-counts">
          <thead>
            <tr>
              <th scope="col">Classe</th>
              <th scope="col">Você</th>
              <th scope="col">Adversário</th>
            </tr>
          </thead>
          <tbody>
            {counts.rows.map((row) => (
              <tr key={row.id}>
                <th scope="row">
                  <ClassificationMark classification={row.id} showLabel />
                </th>
                <td>{row.you}</td>
                <td>{counts.opponentKnown ? row.opponent : '—'}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {!counts.opponentKnown && <p className="support">Os lances do adversário ainda não são classificados.</p>}
      </Card>

      {moments.length > 0 && (
        <Card title="Momentos críticos">
          <ul className="critical-moments">
            {moments.map((move) => (
              <li key={move.ply}>
                <button type="button" className="button button-secondary" onClick={() => onPick(move.ply)}>
                  <span>{notation(move)}</span>
                  <span>{classInfo(markClassOf(move)).label}</span>
                  <span>−{oneDecimal(move.win_chance_loss ?? 0)}</span>
                </button>
              </li>
            ))}
          </ul>
        </Card>
      )}

      <Tactics gameId={game.id} />
    </div>
  )
}

function Tactics({ gameId }: { gameId: number }) {
  const puzzles = useResource(true, `game-puzzles:${gameId}`, () => getPuzzles({ game_id: gameId, limit: 3 }))
  const items = [...(puzzles.data?.items ?? [])].sort((a, b) => (a.move_number ?? 0) - (b.move_number ?? 0))
  if (items.length === 0) return null

  return (
    <Card title="Táticas desta partida">
      <ul className="tactics">
        {items.map((puzzle) => (
          <li key={puzzle.id}>
            <div className="tactic-board">
              <Board
                fen={puzzle.fen}
                orientation={puzzle.color}
                label={`Posição de uma tática do lance ${puzzle.move_number ?? ''}`.trim()}
                compact
              />
            </div>
            {puzzle.move_number !== null && <span className="tactic-move">Lance {puzzle.move_number}</span>}
            <Link
              className="button"
              to={trainingLink({ puzzle: puzzle.id })}
              aria-label={puzzle.move_number === null ? 'Treinar esta tática' : `Treinar a tática do lance ${puzzle.move_number}`}
            >
              Treinar
            </Link>
          </li>
        ))}
      </ul>
    </Card>
  )
}
