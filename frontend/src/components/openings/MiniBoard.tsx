import { defaultPieces } from 'react-chessboard'
import type { Color } from '../../api/types'
import { describePosition } from '../../chess'

const PIECES = ['wP', 'wN', 'wB', 'wR', 'wQ', 'wK', 'bP', 'bN', 'bB', 'bR', 'bQ', 'bK'] as const

const spriteId = (piece: string) => `mini-piece-${piece}`

/** As doze peças, uma vez por página; cada miniatura só as referencia com `use`. */
export function MiniBoardSprite() {
  return (
    <svg className="mini-sprite" width="0" height="0" aria-hidden="true" focusable="false">
      <defs>
        {PIECES.map((piece) => (
          <symbol key={piece} id={spriteId(piece)} viewBox="0 0 45 45">
            {defaultPieces[piece]()}
          </symbol>
        ))}
      </defs>
    </svg>
  )
}

interface Placed {
  piece: string
  column: number
  row: number
}

function placePieces(fen: string, orientation: Color): Placed[] {
  const placed: Placed[] = []
  fen
    .split(' ')[0]
    .split('/')
    .forEach((rank, rankIndex) => {
      let file = 0
      for (const letter of rank) {
        if (/\d/.test(letter)) {
          file += Number(letter)
          continue
        }
        const piece = `${letter === letter.toUpperCase() ? 'w' : 'b'}${letter.toUpperCase()}`
        placed.push({
          piece,
          column: orientation === 'white' ? file : 7 - file,
          row: orientation === 'white' ? rankIndex : 7 - rankIndex,
        })
        file += 1
      }
    })
  return placed
}

const DARK_SQUARES = Array.from({ length: 64 }, (_, index) => [index % 8, Math.floor(index / 8)])
  .filter(([column, row]) => (column + row) % 2 === 1)
  .map(([column, row]) => `M${column} ${row}h1v1h-1z`)
  .join('')

interface MiniBoardProps {
  fen: string
  orientation: Color
  label: string
}

/** Miniatura estática: um SVG sem interação, no mesmo lugar e na mesma orientação do tabuleiro de verdade. */
export function MiniBoard({ fen, orientation, label }: MiniBoardProps) {
  return (
    <svg className="mini-board" viewBox="0 0 8 8" role="img" aria-label={`${label}. ${describePosition(fen)}`}>
      <rect width="8" height="8" fill="var(--color-board-light)" />
      <path d={DARK_SQUARES} fill="var(--color-board-dark)" />
      {placePieces(fen, orientation).map(({ piece, column, row }) => (
        <use key={`${column}-${row}`} href={`#${spriteId(piece)}`} x={column} y={row} width="1" height="1" data-piece={piece} />
      ))}
    </svg>
  )
}
