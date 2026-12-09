import { Link } from 'react-router'
import type { Position } from '../../api/types'
import { formatCount, formatScore } from '../../format'
import { lineNotation, plyNotation } from '../../openingParams'
import { Card } from '../Card'

interface TheoryExitsProps {
  exits: Position['theory_exits']
  /** Partidas na posição: o back pode ter partidas e não saber onde saíram da base. */
  games: number
}

export function TheoryExits({ exits, games }: TheoryExitsProps) {
  const total = exits.by_user + exits.by_opponent + exits.none
  return (
    <Card title="Saídas da teoria">
      {games === 0 ? (
        <p className="empty">Nenhuma partida passou por aqui.</p>
      ) : total === 0 ? (
        <p className="empty">Não foi possível determinar a saída da base nestas partidas.</p>
      ) : (
        <>
          <p>
            Quem saiu da base primeiro: você em{' '}
            {formatCount(exits.by_user, 'partida', 'partidas')}, o adversário em{' '}
            {formatCount(exits.by_opponent, 'partida', 'partidas')}.{' '}
            {formatCount(exits.none, 'partida terminou', 'partidas terminaram')} ainda na base.
          </p>
          {exits.top.length > 0 && (
            <ul className="tree-moves" aria-label="Lances de saída mais comuns">
              {exits.top.map((exit) => {
                const move = plyNotation(exit.ply, exit.san)
                // O mesmo lance pode sair de posições diferentes: o caminho é o que distingue.
                const from = exit.line.length
                  ? `Depois de ${lineNotation(exit.line)}`
                  : 'Na posição inicial'
                return (
                  <li
                    key={[...exit.line.map((m) => m.uci), exit.uci].join(',')}
                    className="exit-row"
                  >
                    <span>
                      {from}: <strong>{move}</strong>
                    </span>
                    <span>
                      {exit.by_user ? 'Você' : 'Adversário'} ·{' '}
                      {formatCount(exit.games, 'partida', 'partidas')} · aproveitamento{' '}
                      {formatScore(exit.score)}
                    </span>
                    <Link
                      className="text-action"
                      to={`/partidas/${exit.example.game_id}?ply=${exit.example.ply}`}
                    >
                      Ver exemplo
                      <span className="visually-hidden">
                        {' '}
                        de {move}, {from[0].toLowerCase() + from.slice(1)}
                      </span>
                    </Link>
                  </li>
                )
              })}
            </ul>
          )}
          <p className="support">
            “Na base” quer dizer que a posição consta na base de nomes de aberturas, não que o lance
            é bom.
          </p>
        </>
      )}
    </Card>
  )
}
