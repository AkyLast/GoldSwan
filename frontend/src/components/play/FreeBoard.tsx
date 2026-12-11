import { useMemo } from 'react'
import { useNavigate } from 'react-router'
import { Board, type SquareHighlight } from '../Board'
import { Card } from '../Card'
import { MovePicker } from '../MovePicker'
import { Notice } from '../Notice'
import { COLOR_NAME, uciSquares } from '../../chess'
import { END_REASON_TEXT } from '../../gameEnd'
import { legalMoves, plyNotation } from '../../openingParams'
import { playLink, type PlayParams } from '../../play/params'
import { replay, toPgn } from '../../play/rules'
import { Disclosure } from '../Disclosure'
import { FenPanel } from './FenPanel'
import { PgnExport } from './PgnExport'
import { PlyList } from './PlyList'

/** Tabuleiro livre: as duas cores são suas. O estado (posição inicial, lances, lance mostrado, lado) fica na URL. */
export function FreeBoard({ params }: { params: PlayParams }) {
  const navigate = useNavigate()
  const { fen, line, ply, flip } = params
  const all = useMemo(() => replay(fen, line), [fen, line])
  const view = useMemo(() => replay(fen, line.slice(0, ply)), [fen, line, ply])
  const [number, turn] = [Number(fen.split(' ')[5]) || 1, fen.split(' ')[1]]
  const startBlack = turn === 'b'

  const update = (change: Partial<PlayParams>) =>
    navigate(playLink({ ...params, mode: 'free', ...change }), { replace: true })

  const play = (uci: string) => {
    // Jogar de um lance anterior abre uma variante: o que vinha depois sai da linha.
    const next = [...line.slice(0, ply), uci]
    update({ line: next, ply: next.length })
  }

  const lastPly = ply > 0 ? view.plies[ply - 1] : null
  const highlights: SquareHighlight[] = lastPly
    ? Object.values(uciSquares(lastPly.uci)).map((square) => ({ square, tone: 'move' }))
    : []
  const orientation = flip ? 'black' : 'white'
  const label = lastPly
    ? `Posição depois de ${plyNotation((startBlack ? 1 : 0) + ply + (number - 1) * 2, lastPly.san)}`
    : 'Posição inicial'
  const end = view.end
  const pgn = useMemo(() => toPgn(fen, line.slice(0, ply), { end }), [fen, line, ply, end])
  const branching = ply < all.plies.length
  const legal = useMemo(() => (end ? [] : legalMoves(view.fen)), [end, view.fen])

  return (
    <div className="game-layout">
      <div className="card game-board">
        <Board
          fen={view.fen}
          orientation={orientation}
          highlights={highlights}
          label={label}
          onMove={end ? undefined : play}
        />
        <div className="board-caption">
          <span>{end ? 'Fim de partida' : `Vez das ${COLOR_NAME[view.turn]}`}</span>
          <span className="support">Você joga as duas cores.</span>
        </div>
        {!end && <MovePicker legal={legal} blocked={false} onPlay={play} />}
        <div className="controls free-controls" role="group" aria-label="Controles do tabuleiro">
          <button
            type="button"
            className="button button-secondary"
            onClick={() => ply > 0 && update({ ply: ply - 1 })}
            aria-disabled={ply === 0}
          >
            Desfazer
          </button>
          <button
            type="button"
            className="button button-secondary"
            onClick={() => branching && update({ ply: ply + 1 })}
            aria-disabled={!branching}
          >
            Refazer
          </button>
          <button type="button" className="button button-secondary" onClick={() => update({ flip: !flip })}>
            Virar o tabuleiro
          </button>
          <button
            type="button"
            className="button button-secondary"
            onClick={() => line.length > 0 && update({ line: [], ply: 0 })}
            aria-disabled={line.length === 0}
          >
            Recomeçar
          </button>
        </div>
      </div>

      <div className="game-side">
        {end && (
          <Notice title={`Fim de partida: ${end.winner ? `as ${COLOR_NAME[end.winner]} vencem` : 'empate'} ${END_REASON_TEXT[end.reason]}`} />
        )}
        {params.fenInvalid && <Notice title="A posição inicial do endereço era inválida: voltei à posição padrão" />}
        {all.invalidAt !== null && <Notice title="Alguns lances da URL eram ilegais e foram ignorados" />}
        <Card title="Lances">
          {branching && (
            <p className="support" role="status">
              Você voltou a um lance anterior. O próximo lance cria uma variante e apaga o que vinha depois.
            </p>
          )}
          <PlyList
            plies={all.plies}
            startNumber={number}
            startBlack={startBlack}
            cursor={ply}
            onSelect={(next) => update({ ply: next })}
          />
          {ply > 0 && (
            <div className="button-row">
              <button type="button" className="button button-secondary" onClick={() => update({ ply: 0 })}>
                Ir para o início
              </button>
            </div>
          )}
          <PgnExport pgn={pgn} />
        </Card>
        <Card title="Posição">
          <Disclosure summary="FEN: copiar e colar">
            <FenPanel fen={view.fen} onUse={(next) => update({ fen: next, line: [], ply: 0 })} />
          </Disclosure>
        </Card>
      </div>
    </div>
  )
}
