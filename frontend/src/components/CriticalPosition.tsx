import { Link } from 'react-router'
import { getGame, getWorstMoves } from '../api/client'
import type { GameDetail, WorstMove } from '../api/types'
import { COLOR_NAME, formatChance, notation, uciSquares } from '../chess'
import { useResource } from '../hooks/useResource'
import { useShowArrows } from '../hooks/useShowArrows'
import { Board } from './Board'
import { Card } from './Card'
import { periodStart } from './Filters'
import { Loading } from './Loading'
import { WinChart } from './WinChart'

interface Critical {
  worst: WorstMove
  /** false: não houve erro nos últimos 30 dias e o lance vem do histórico todo. */
  recent: boolean
  /** null se o detalhe falhar: o card continua, sem o gráfico. */
  detail: GameDetail | null
}

/** Receita de docs/API.md, "Card Posição crítica". */
async function loadCritical(): Promise<Critical | null> {
  let { moves } = await getWorstMoves({ from: periodStart('30'), limit: 1 })
  const recent = moves.length > 0
  if (!recent) ({ moves } = await getWorstMoves({ limit: 1 }))
  const worst = moves[0]
  if (!worst) return null
  const detail = await getGame(worst.game.id).catch(() => null)
  return { worst, recent, detail }
}

export function CriticalPosition({ refreshKey }: { refreshKey: string }) {
  const { data, error, loading, reload } = useResource(true, refreshKey, loadCritical)

  return (
    <Card title="Posição crítica">
      {error ? (
        // Sem role="alert": é um bloco secundário e não deve interromper o leitor de tela.
        <>
          <p className="text-danger" role="status">
            {error.message}
          </p>
          <div>
            <button type="button" className="button button-secondary" onClick={reload}>
              Recarregar posição
            </button>
          </div>
        </>
      ) : data ? (
        <Position {...data} />
      ) : (
        loading ? (
          <Loading label="Carregando a posição crítica…" variant="board" />
        ) : (
          <p className="muted">Analise partidas para ver aqui o seu pior lance.</p>
        )
      )}
    </Card>
  )
}

function Position({ worst, recent, detail }: Critical) {
  const { game, ply, move_number, best, played, fen_before } = worst
  const [showArrows] = useShowArrows()
  const href = `/partidas/${game.id}?ply=${ply}`
  const opening = detail?.game.opening_family || game.opening_name
  const move = notation({ move_number, color: game.color, san: played.san })

  return (
    <>
      <p className="support">
        {opening}, você de {COLOR_NAME[game.color]}. Pior lance{' '}
        {recent ? 'dos últimos 30 dias' : 'de todo o histórico'}.
      </p>
      <Board
        fen={fen_before}
        orientation={game.color}
        highlights={Object.values(uciSquares(played.uci)).map((square) => ({ square, tone: 'error' }))}
        arrow={showArrows && best ? uciSquares(best.uci) : undefined}
        label={`Posição antes de ${move}`}
      />
      {detail && detail.moves.length > 0 && (
        <WinChart moves={detail.moves} selectedPly={ply} />
      )}
      <p className="muted">
        Lance {move_number}: sua chance caiu de {formatChance(worst.win_chance_before)} para{' '}
        {formatChance(worst.win_chance_after)}.{best && ` O melhor era ${best.san}.`}
      </p>
      <div>
        <Link className="button button-secondary" to={href}>
          Ver na partida
        </Link>
      </div>
    </>
  )
}
