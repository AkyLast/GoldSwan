import { useEffect, useId, useMemo, useRef, useState, type CSSProperties } from 'react'
import { Chess, type Square } from 'chess.js'
import { Chessboard } from 'react-chessboard'
import type { Color } from '../api/types'
import { describePosition } from '../chess'
import { classInfo } from '../classes'
import { ClassificationMark } from './ClassificationMark'
import { PromotionPicker, type PromotionPiece } from './PromotionPicker'

export interface SquareHighlight {
  square: string
  tone: 'move' | 'error' | 'class'
  /** Com tone 'class': id da classe do lance, que dá a cor do realce. */
  classification?: string
}

export const PIECE_MOVE_MS = 250
export const PIECE_SETTLE_MS = 100

export interface BoardBadge {
  square: string
  classification: string
  arriving?: boolean
}

const ARROW_TEXT: Record<BoardArrow['role'], string> = {
  best: 'Seta do melhor lance',
  bad: 'Seta vermelha do lance jogado',
  engine: 'Seta verde de melhor lance do motor',
  played: 'Seta azul de lance mais jogado',
}

export interface BoardArrow {
  from: string
  to: string
  role: 'best' | 'bad' | 'engine' | 'played'
  dimmed?: boolean
  spoken?: string
}

const ARROW_COLOR: Record<BoardArrow['role'], string> = {
  best: 'var(--color-arrow-best)',
  bad: 'var(--color-arrow-bad)',
  engine: 'var(--color-arrow-best)',
  played: 'var(--color-arrow-played)',
}

export const ARROW_OPACITY = 0.9
export const DIMMED_ARROW_SHARE = 30
export const PLAYED_ARROW_SHARE = 84

const ARROW_OPTIONS = {
  colors: { default: '#ffaa00', shift: '#4caf50', ctrl: '#f44336', alt: '#9c27b0', meta: '#fbbf24' },
  color: '#ffaa00',
  secondaryColor: '#4caf50',
  tertiaryColor: '#f44336',
  arrowLengthReducerDenominator: 8,
  sameTargetArrowLengthReducerDenominator: 4,
  arrowWidthDenominator: 5,
  activeArrowWidthMultiplier: 0.9,
  opacity: ARROW_OPACITY,
  activeOpacity: 0.5,
  arrowStartOffset: 0,
}

function arrowColor({ role, dimmed }: BoardArrow): string {
  const share = dimmed ? DIMMED_ARROW_SHARE : role === 'played' ? PLAYED_ARROW_SHARE : 100
  return share === 100 ? ARROW_COLOR[role] : `color-mix(in srgb, ${ARROW_COLOR[role]} ${share}%, transparent)`
}

/** Posição da casa em porcentagem do tabuleiro (canto superior esquerdo), nas duas orientações. */
export function squarePosition(square: string, orientation: Color): { left: number; top: number } {
  const file = square.charCodeAt(0) - 97
  const rank = Number(square[1])
  const column = orientation === 'white' ? file : 7 - file
  const row = orientation === 'white' ? 8 - rank : rank - 1
  return { left: column * 12.5, top: row * 12.5 }
}

interface BoardProps {
  fen: string
  orientation: Color
  highlights?: SquareHighlight[]
  /** Seta do melhor lance. */
  arrow?: { from: string; to: string }
  /** Setas com papel (melhor lance, lance ruim); somam-se a `arrow`. */
  arrows?: BoardArrow[]
  /** Selo da classe no canto superior direito da casa. */
  badge?: BoardBadge
  /** Contexto lido antes da posição, ex.: "Posição antes de 3... Nf6". */
  label: string
  /** Miniatura: sem coordenadas, que cobririam as peças. */
  compact?: boolean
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

/** Lances legais da casa; uma promoção aparece uma vez para cada peça possível. */
function legalFrom(fen: string, square: string) {
  try {
    return new Chess(fen).moves({ square: square as Square, verbose: true })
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

function placement(fen: string): string {
  return new Chess(fen)
    .board()
    .flat()
    .flatMap((piece) => (piece ? [`${piece.color}${piece.type.toUpperCase()}-${piece.square}`] : []))
    .sort()
    .join()
}

function piecesAtRest(root: HTMLElement, expected: string): boolean {
  const pieces = [...root.querySelectorAll<HTMLElement>('[data-piece]')]
  return (
    pieces.every((piece) => !piece.style.transition) &&
    pieces.map((piece) => `${piece.dataset.piece}-${piece.id.slice(-2)}`).sort().join() === expected
  )
}

const HIGHLIGHT: Record<'move' | 'error', CSSProperties> = {
  move: tint('--color-warning', 45),
  error: { ...tint('--color-danger', 35), boxShadow: 'inset 0 0 0 3px var(--color-danger)' },
}

export function Board({ fen, orientation, highlights = [], arrow, arrows = [], badge, label, compact = false, onMove }: BoardProps) {
  // O id entra em seletores da biblioteca: só letras e números.
  const id = `board${useId().replace(/[^a-zA-Z0-9]/g, '')}`
  const reducedMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false
  const surface = useRef<HTMLDivElement>(null)

  // A seleção vale só para a posição em que foi feita.
  const [picked, setPicked] = useState<{ fen: string; square: string } | null>(null)
  const selected = onMove && picked?.fen === fen ? picked.square : null
  const targets = selected ? legalFrom(fen, selected) : []

  // Promoção à espera da escolha da peça (vale só para a posição em que começou).
  const [promoting, setPromoting] = useState<{ fen: string; from: string; to: string } | null>(null)
  const pending = onMove && promoting?.fen === fen ? promoting : null
  const frame = useRef<HTMLDivElement>(null)

  function tryMove(from: string, to: string): boolean {
    const candidates = legalFrom(fen, from).filter((candidate) => candidate.to === to)
    if (candidates.length === 0 || !onMove) return false
    setPicked(null)
    if (candidates.some((candidate) => candidate.promotion)) {
      // O lance só sai depois da escolha da peça; o arrastar volta a peça até lá.
      setPromoting({ fen, from, to })
      return false
    }
    const move = candidates[0]
    onMove(`${move.from}${move.to}`)
    return true
  }

  function choose(piece: PromotionPiece) {
    if (!pending || !onMove) return
    setPromoting(null)
    onMove(`${pending.from}${pending.to}${piece}`)
  }

  function cancelPromotion() {
    setPromoting(null)
    // O foco volta para o tabuleiro: o seletor sumiu com ele dentro.
    queueMicrotask(() => frame.current?.focus())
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

  const [landedFen, setLandedFen] = useState<string | null>(null)
  if (landedFen !== null && landedFen !== fen) setLandedFen(null)
  const inFlight = Boolean(badge?.arriving) && landedFen !== fen
  useEffect(() => {
    const root = surface.current
    if (!root || !inFlight) return
    const expected = placement(fen)
    let still = 0
    let frame = requestAnimationFrame(function check() {
      still = piecesAtRest(root, expected) ? still + 1 : 0
      if (still === 2) setLandedFen(fen)
      else frame = requestAnimationFrame(check)
    })
    return () => cancelAnimationFrame(frame)
  }, [inFlight, fen])

  const squareStyles: Record<string, CSSProperties> = Object.fromEntries(
    highlights.map((h) => [
      h.square,
      h.tone === 'class' ? tint(`--color-class-${classInfo(h.classification ?? '').id}`, 35) : HIGHLIGHT[h.tone],
    ]),
  )
  const allArrows: BoardArrow[] = [...(arrow ? [{ ...arrow, role: 'best' as const }] : []), ...arrows]
  const arrowText = allArrows
    .map((item) => ` ${item.spoken ?? ARROW_TEXT[item.role]}: de ${item.from} para ${item.to}.`)
    .join('')
  const position = useMemo(() => describePosition(fen), [fen])
  if (selected) squareStyles[selected] = { ...squareStyles[selected], ...SELECTED }
  for (const { to } of targets) squareStyles[to] = { ...squareStyles[to], ...TARGET }

  return (
    <div
      ref={frame}
      tabIndex={onMove ? -1 : undefined}
      className="board"
      role={onMove ? 'group' : 'img'}
      aria-label={`${label}.${arrowText} ${position}`}
      style={{ ['--piece-move' as string]: `${PIECE_MOVE_MS}ms` }}
    >
      {/* Só leitura: inert, porque a biblioteca cria elementos focáveis para arrastar peças. */}
      <div ref={surface} inert={!onMove || pending !== null}>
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
            showNotation: !compact,
            allowDrawingArrows: false,
            showAnimations: !reducedMotion,
            animationDurationInMs: PIECE_MOVE_MS + PIECE_SETTLE_MS,
            darkSquareStyle: { backgroundColor: 'var(--color-board-dark)' },
            lightSquareStyle: { backgroundColor: 'var(--color-board-light)' },
            darkSquareNotationStyle: { color: 'var(--color-text)' },
            lightSquareNotationStyle: { color: 'var(--color-text)' },
            alphaNotationStyle: { ...NOTATION, bottom: 1, right: 2 },
            numericNotationStyle: { ...NOTATION, top: 2, left: 2 },
            squareStyles,
            arrowOptions: ARROW_OPTIONS,
            arrows: allArrows.map((item) => ({
              startSquare: item.from,
              endSquare: item.to,
              color: arrowColor(item),
            })),
          }}
        />
      </div>
      {badge && (
        <span
          className={inFlight ? 'board-badge board-badge-arriving' : 'board-badge'}
          aria-hidden="true"
          data-square={badge.square}
          style={{ left: `${squarePosition(badge.square, orientation).left + 12.5}%`, top: `${squarePosition(badge.square, orientation).top}%` }}
        >
          <ClassificationMark classification={badge.classification} />
        </span>
      )}
      {pending && (
        <PromotionPicker
          color={fen.split(' ')[1] === 'w' ? 'white' : 'black'}
          allowed={promotionPieces(fen, pending.from, pending.to)}
          onChoose={choose}
          onCancel={cancelPromotion}
        />
      )}
    </div>
  )
}

function promotionPieces(fen: string, from: string, to: string): PromotionPiece[] {
  return legalFrom(fen, from)
    .filter((move) => move.to === to && move.promotion)
    .map((move) => move.promotion as PromotionPiece)
}
