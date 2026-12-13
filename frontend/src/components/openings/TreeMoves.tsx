import type { EvalRules, MoveEvalItem, Position, TreeMove } from '../../api/types'
import { formatChance } from '../../chess'
import { formatCount, formatScore } from '../../format'
import { plyNotation } from '../../openingParams'
import { Card } from '../Card'
import { MoveEvalContent, focusHandlers } from './EngineCard'
import { ResultBar, TheoryBadge, recordText } from './shared'

/** O que a árvore sabe do motor; sem isto (ou com `enabled` falso) a coluna "Motor" não aparece. */
export interface TreeEngine {
  enabled: boolean
  items: Record<string, MoveEvalItem>
  rules: EvalRules | null
  /** Os lances que a tela está pedindo ao servidor agora (visíveis, até 12). */
  requested: readonly string[]
  /** A espera acabou (60 s ou erro): lance pendente vira "o motor não respondeu". */
  stalled: boolean
  /** `ref` de cada linha, para saber quais estão na tela. */
  rowRef: (uci: string) => (element: Element | null) => void
}

interface TreeMovesProps {
  position: Position
  /** Meio-lance dos lances da lista. */
  ply: number
  filtered: boolean
  saving: boolean
  onPlay?: (uci: string) => void
  onMark?: (uci: string) => void
  onShowGames: (uci: string) => void
  onFocusMove?: (uci: string | null) => void
  engine?: TreeEngine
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
          <MoveTable label="Lances jogados" moves={played} {...actions} />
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

function MoveTable({
  label,
  moves,
  ply,
  saving,
  onPlay,
  onMark,
  onShowGames,
  onFocusMove,
  engine,
}: Omit<TreeMovesProps, 'position' | 'filtered'> & { label: string; moves: TreeMove[] }) {
  const withEngine = Boolean(engine?.enabled)
  return (
    <div className="tree-table-wrap">
      <table className="data-table tree-table" aria-label={label}>
        <thead>
          <tr>
            <th scope="col">Lance</th>
            <th scope="col" className="tree-col-games">
              Partidas
            </th>
            <th scope="col">Vitórias, empates e derrotas</th>
            <th scope="col">Aproveitamento</th>
            <th scope="col">Na base</th>
            {withEngine && (
              <th scope="col" className="tree-eval">
                Motor<span className="visually-hidden">: avaliação depois do lance</span>
              </th>
            )}
            <th scope="col">
              <span className="visually-hidden">Ações</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {moves.map((move) => {
            const text = plyNotation(ply, move.san)
            return (
              <tr key={move.uci} ref={engine?.rowRef(move.uci)} {...focusHandlers(move.uci, onFocusMove)}>
                <th scope="row" className="tree-col-move">
                  <button
                    type="button"
                    className="button button-secondary tree-move-play"
                    onClick={() => onPlay?.(move.uci)}
                    disabled={!onPlay}
                    title={move.opening ? `${move.opening.name}. Ver a posição depois deste lance` : 'Ver a posição depois deste lance'}
                  >
                    {text}
                  </button>
                  {move.in_repertoire && <span className="badge">No repertório</span>}
                </th>
                <td className="tree-col-games">
                  <span className="tree-label" aria-hidden="true">
                    Partidas:{' '}
                  </span>
                  {move.games.toLocaleString('pt-BR')}
                </td>
                <td className="tree-col-bar">
                  <ResultBar wins={move.wins} draws={move.draws} losses={move.losses} />
                </td>
                <td className="tree-col-score">
                  <span className="tree-label" aria-hidden="true">
                    Aproveitamento:{' '}
                  </span>
                  <span>{formatScore(move.score)}</span>
                  <span className="support" aria-hidden="true">
                    {move.avg_win_chance === null
                      ? 'Chance de vitória —'
                      : `Chance de vitória ${formatChance(move.avg_win_chance)}`}
                  </span>
                  <span className="visually-hidden">
                    {move.avg_win_chance === null
                      ? 'Chance média de vitória: — (nenhuma partida analisada)'
                      : `Chance média de vitória: ${formatChance(move.avg_win_chance)} (${formatCount(move.analyzed_games, 'partida analisada', 'partidas analisadas')})`}
                  </span>
                </td>
                <td className="tree-col-theory">
                  <TheoryBadge inTheory={move.in_theory} />
                </td>
                {withEngine && (
                  <td className="tree-eval">
                    <span className="tree-label" aria-hidden="true">
                      Motor:{' '}
                    </span>
                    <MoveEvalContent
                      item={engine!.items[move.uci]}
                      requested={engine!.requested.includes(move.uci)}
                      rules={engine!.rules}
                      stalled={engine!.stalled}
                    />
                  </td>
                )}
                <td className="tree-col-actions">
                  <button
                    type="button"
                    className="button button-link"
                    aria-label={`Ver partidas com ${text}`}
                    onClick={() => onShowGames(move.uci)}
                  >
                    Ver partidas
                  </button>
                  {onMark && !move.in_repertoire && (
                    <button
                      type="button"
                      className="button button-link"
                      aria-label={`Marcar no repertório: ${text}`}
                      onClick={() => onMark(move.uci)}
                      disabled={saving}
                    >
                      Marcar no repertório
                    </button>
                  )}
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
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
  onFocusMove,
  engine,
}: Omit<TreeMovesProps, 'position' | 'filtered'> & { label: string; moves: TreeMove[] }) {
  return (
    <ul className="tree-moves" aria-label={label}>
      {moves.map((move) => {
        const text = plyNotation(ply, move.san)
        return (
          <li key={move.uci} className="tree-move" ref={engine?.rowRef(move.uci)} {...focusHandlers(move.uci, onFocusMove)}>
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
            {engine?.enabled && (engine.items[move.uci] || engine.requested.includes(move.uci)) && (
              <p className="tree-engine">
                <span className="support" aria-hidden="true">
                  Motor:{' '}
                </span>
                <MoveEvalContent
                  item={engine.items[move.uci]}
                  requested={engine.requested.includes(move.uci)}
                  rules={engine.rules}
                  stalled={engine.stalled}
                />
              </p>
            )}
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
