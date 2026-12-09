import { useEffect, useId, useRef, useState, type CSSProperties } from 'react'
import { Chess, type Square } from 'chess.js'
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
  /** Com ele o tabuleiro aceita lances (arrastar ou clicar origem e destino). */
  onMove?: (uci: string) => void
}

const tint = (token: string, percent: number): CSSProperties => ({
  backgroundImage: `linear-gradient(color-mix(in srgb, var(${token}) ${percent}%, transparent) 0 0)`,
})

// Coordenadas pequenas e no canto, para não cobrir as peças em telas estreitas.
const NOTATION: CSSProperties = { fontSize: 'clamp(8px, 2.4vw, 11px)', lineHeight: 1 }

const SELECTED: CSSProperties = { boxShadow: 'inset 0 0 0 3px var(--color-primary-strong)' }
const TARGET: CSSProperties = {
  backgroundImage:
    'radial-gradient(color-mix(in srgb, var(--color-primary-strong) 55%, transparent) 22%, transparent 24%)',
}

/** Lances legais da casa; promoção vira sempre dama (as outras saem pela lista de lances). */
function legalFrom(fen: string, square: string) {
  try {
    return new Chess(fen)
      .moves({ square: square as Square, verbose: true })
      .filter((move) => !move.promotion || move.promotion === 'q')
  } catch {
    return []
  }
}

const PIECE_NAME: Record<string, string> = {
  P: 'peão',
  N: 'cavalo',
  B: 'bispo',
  R: 'torre',
  Q: 'dama',
  K: 'rei',
}

/**
 * A biblioteca não deixa configurar o dnd-kit: cada peça vira parada de Tab, sem nome, e os
 * avisos de arrastar saem em inglês. Aqui o teclado fica com o seletor de lances (fora do
 * tabuleiro): as peças saem da ordem de Tab, ganham nome em português e os avisos são silenciados.
 */
export function tidyBoardDom(root: HTMLElement) {
  const set = (element: Element, name: string, value: string) => {
    if (element.getAttribute(name) !== value) element.setAttribute(name, value)
  }
  // O div da peça fica dentro do que a biblioteca torna arrastável (e parada de Tab).
  for (const pieceElement of root.querySelectorAll('[data-piece]')) {
    const element = pieceElement.parentElement
    if (!element || element === root) continue
    for (const name of ['aria-roledescription', 'aria-describedby', 'aria-pressed', 'aria-disabled']) {
      element.removeAttribute(name)
    }
    set(element, 'tabindex', '-1')
    set(element, 'role', 'img')
    const piece = pieceElement.id.match(/-piece-([wb])([PNBRQK])-([a-h][1-8])$/)
    if (piece) {
      const [, color, type, square] = piece
      const feminine = type === 'R' || type === 'Q'
      const tone = color === 'w' ? (feminine ? 'branca' : 'branco') : feminine ? 'preta' : 'preto'
      set(element, 'aria-label', `${PIECE_NAME[type]} ${tone} em ${square}`)
    }
  }
  for (const element of root.querySelectorAll('[id^="DndDescribedBy"], [id^="DndLiveRegion"]')) {
    set(element, 'aria-hidden', 'true')
    if (element.hasAttribute('aria-live')) set(element, 'aria-live', 'off')
  }
}

const HIGHLIGHT: Record<SquareHighlight['tone'], CSSProperties> = {
  move: tint('--color-warning', 45),
  error: { ...tint('--color-danger', 35), boxShadow: 'inset 0 0 0 3px var(--color-danger)' },
}

export function Board({ fen, orientation, highlights = [], arrow, label, onMove }: BoardProps) {
  // O id entra em seletores da biblioteca: só letras e números.
  const id = `board${useId().replace(/[^a-zA-Z0-9]/g, '')}`
  const reducedMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false
  const surface = useRef<HTMLDivElement>(null)
  const arrowText = arrow ? ` Seta do melhor lance: de ${arrow.from} para ${arrow.to}.` : ''

  // A seleção vale só para a posição em que foi feita.
  const [picked, setPicked] = useState<{ fen: string; square: string } | null>(null)
  const selected = onMove && picked?.fen === fen ? picked.square : null
  const targets = selected ? legalFrom(fen, selected) : []

  function tryMove(from: string, to: string): boolean {
    const move = legalFrom(fen, from).find((candidate) => candidate.to === to)
    if (!move || !onMove) return false
    setPicked(null)
    onMove(`${move.from}${move.to}${move.promotion ?? ''}`)
    return true
  }

  function clickSquare(square: string) {
    if (selected && tryMove(selected, square)) return
    const canPick = square !== selected && legalFrom(fen, square).length > 0
    setPicked(canPick ? { fen, square } : null)
  }

  const interactive = Boolean(onMove)
  useEffect(() => {
    const root = surface.current
    if (!root || !interactive) return
    tidyBoardDom(root)
    const observer = new MutationObserver(() => tidyBoardDom(root))
    observer.observe(root, { childList: true, subtree: true, attributes: true })
    return () => observer.disconnect()
  }, [interactive])

  const squareStyles: Record<string, CSSProperties> = Object.fromEntries(
    highlights.map((h) => [h.square, HIGHLIGHT[h.tone]]),
  )
  if (selected) squareStyles[selected] = { ...squareStyles[selected], ...SELECTED }
  for (const { to } of targets) squareStyles[to] = { ...squareStyles[to], ...TARGET }

  return (
    <div
      className="board"
      role={onMove ? 'group' : 'img'}
      aria-label={`${label}.${arrowText} ${describePosition(fen)}`}
    >
      {/* Só leitura: inert, porque a biblioteca cria elementos focáveis para arrastar peças. */}
      <div ref={surface} inert={!onMove}>
        <Chessboard
          options={{
            id,
            position: fen,
            boardOrientation: orientation,
            allowDragging: Boolean(onMove),
            // Só as peças de quem tem a vez.
            canDragPiece: ({ piece }) => piece.pieceType[0] === fen.split(' ')[1],
            onPieceDrop: ({ sourceSquare, targetSquare }) =>
              targetSquare ? tryMove(sourceSquare, targetSquare) : false,
            onSquareClick: ({ square }) => clickSquare(square),
            allowDrawingArrows: false,
            showAnimations: !reducedMotion,
            animationDurationInMs: 150,
            darkSquareStyle: { backgroundColor: 'var(--color-board-dark)' },
            lightSquareStyle: { backgroundColor: 'var(--color-board-light)' },
            darkSquareNotationStyle: { color: 'var(--color-text)' },
            lightSquareNotationStyle: { color: 'var(--color-text)' },
            alphaNotationStyle: { ...NOTATION, bottom: 1, right: 2 },
            numericNotationStyle: { ...NOTATION, top: 2, left: 2 },
            squareStyles,
            arrows: arrow
              ? [{ startSquare: arrow.from, endSquare: arrow.to, color: 'var(--color-primary-strong)' }]
              : [],
          }}
        />
      </div>
    </div>
  )
}
