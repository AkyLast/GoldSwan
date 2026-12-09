import type { Position, TreeMove } from '../../api/types'
import { formatChance } from '../../chess'
import { formatCount } from '../../format'
import { plyNotation } from '../../openingParams'
import { Card } from '../Card'
import { TheoryBadge, recordText } from './shared'

interface TreeMovesProps {
  position: Position
  /** Meio-lance dos lances da lista. */
  ply: number
  filtered: boolean
  saving: boolean
  onPlay?: (uci: string) => void
  onMark?: (uci: string) => void
  onShowGames: (uci: string) => void
}

export function TreeMoves({ position, filtered, ...actions }: TreeMovesProps) {
  const played = position.moves.filter((m) => m.games > 0)
  const unplayed = position.moves.filter((m) => m.games === 0)
  const scope = filtered ? ' com esses filtros' : ''

  return (
    <>
      <Card title="Lances jogados">
        {played.length === 0 ? (
          <p className="empty">Nenhuma partida seguiu daqui{scope}.</p>
        ) : (
          <MoveItems label="Lances jogados" moves={played} {...actions} />
        )}
      </Card>
      {unplayed.length > 0 && (
        <Card
          title={
            position.user_to_move
              ? 'Teoria que você ainda não jogou'
              : 'Teoria que ainda não jogaram contra você'
          }
        >
          <p className="support">Continuações da base sem partidas{scope}.</p>
          <MoveItems label="Continuações sem partidas" moves={unplayed} {...actions} />
        </Card>
      )}
    </>
  )
}

function MoveItems({
  label,
  moves,
  ply,
  saving,
  onPlay,
  onMark,
  onShowGames,
}: Omit<TreeMovesProps, 'position' | 'filtered'> & { label: string; moves: TreeMove[] }) {
  return (
    <ul className="tree-moves" aria-label={label}>
      {moves.map((move) => {
        const text = plyNotation(ply, move.san)
        return (
          <li key={move.uci} className="tree-move">
            <div className="tree-move-head">
              <button
                type="button"
                className="button button-secondary tree-move-play"
                onClick={() => onPlay?.(move.uci)}
                disabled={!onPlay}
                title="Ver a posição depois deste lance"
              >
                {text}
              </button>
              <TheoryBadge inTheory={move.in_theory} />
              {move.in_repertoire && <span className="badge">No repertório</span>}
            </div>
            {move.opening && <p className="support">{move.opening.name}</p>}
            {move.games > 0 && (
              <>
                <p>{recordText(move)}</p>
                <p className="support">
                  {move.avg_win_chance === null
                    ? 'Chance média de vitória: — (nenhuma partida analisada)'
                    : `Chance média de vitória: ${formatChance(move.avg_win_chance)} (${formatCount(move.analyzed_games, 'partida analisada', 'partidas analisadas')})`}
                </p>
              </>
            )}
            <div className="tree-move-actions">
              {move.games > 0 && (
                <button
                  type="button"
                  className="button button-link"
                  onClick={() => onShowGames(move.uci)}
                >
                  Ver partidas
                  <span className="visually-hidden"> com {text}</span>
                </button>
              )}
              {onMark && !move.in_repertoire && (
                <button
                  type="button"
                  className="button button-link"
                  onClick={() => onMark(move.uci)}
                  disabled={saving}
                >
                  Marcar no repertório
                  <span className="visually-hidden">: {text}</span>
                </button>
              )}
            </div>
          </li>
        )
      })}
    </ul>
  )
}
