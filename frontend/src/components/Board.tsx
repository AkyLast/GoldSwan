import { useId, type CSSProperties } from 'react'
import { Chessboard } from 'react-chessboard'
import type { Color } from '../api/types'
import { describePosition } from '../chess'

export interface SquareHighlight {
  square: string
  tone: 'move' | 'error'
}

interface BoardProps {
  fen: string
  orientation: Color
  highlights?: SquareHighlight[]
  /** Seta do melhor lance. */
  arrow?: { from: string; to: string }
  /** Contexto lido antes da posição, ex.: "Posição antes de 3... Nf6". */
  label: string
}

const tint = (token: string, percent: number): CSSProperties => ({
  backgroundImage: `linear-gradient(color-mix(in srgb, var(${token}) ${percent}%, transparent) 0 0)`,
})

// Coordenadas pequenas e no canto, para não cobrir as peças em telas estreitas.
const NOTATION: CSSProperties = { fontSize: 'clamp(8px, 2.4vw, 11px)', lineHeight: 1 }

const HIGHLIGHT: Record<SquareHighlight['tone'], CSSProperties> = {
  move: tint('--color-warning', 45),
  error: { ...tint('--color-danger', 35), boxShadow: 'inset 0 0 0 3px var(--color-danger)' },
}

/** Tabuleiro só de leitura. */
export function Board({ fen, orientation, highlights = [], arrow, label }: BoardProps) {
  // O id entra em seletores da biblioteca: só letras e números.
  const id = `board${useId().replace(/[^a-zA-Z0-9]/g, '')}`
  const reducedMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false
  const arrowText = arrow ? ` Seta do melhor lance: de ${arrow.from} para ${arrow.to}.` : ''

  return (
    <div className="board" role="img" aria-label={`${label}.${arrowText} ${describePosition(fen)}`}>
      {/* inert: a biblioteca cria elementos focáveis para arrastar peças, que aqui não existe. */}
      <div inert>
        <Chessboard
          options={{
            id,
            position: fen,
            boardOrientation: orientation,
            allowDragging: false,
            allowDrawingArrows: false,
            showAnimations: !reducedMotion,
            animationDurationInMs: 150,
            darkSquareStyle: { backgroundColor: 'var(--color-board-dark)' },
            lightSquareStyle: { backgroundColor: 'var(--color-board-light)' },
            darkSquareNotationStyle: { color: 'var(--color-text)' },
            lightSquareNotationStyle: { color: 'var(--color-text)' },
            alphaNotationStyle: { ...NOTATION, bottom: 1, right: 2 },
            numericNotationStyle: { ...NOTATION, top: 2, left: 2 },
            squareStyles: Object.fromEntries(highlights.map((h) => [h.square, HIGHLIGHT[h.tone]])),
            arrows: arrow
              ? [{ startSquare: arrow.from, endSquare: arrow.to, color: 'var(--color-primary-strong)' }]
              : [],
          }}
        />
      </div>
    </div>
  )
}
