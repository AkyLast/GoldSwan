import { memo, useCallback, useLayoutEffect, useRef } from 'react'
import type { GameMove } from '../api/types'
import { classInfo, markClassOf } from '../classes'
import { ClassificationMark } from './ClassificationMark'
import { Icon } from './Icon'

interface MoveStripProps {
  moves: GameMove[]
  selectedPly: number
  onSelect: (ply: number) => void
}

const reducedMotion = () =>
  typeof window.matchMedia === 'function' && window.matchMedia('(prefers-reduced-motion: reduce)').matches

export function MoveStrip({ moves, selectedPly, onSelect }: MoveStripProps) {
  const scroller = useRef<HTMLOListElement>(null)
  const first = useRef(true)

  useLayoutEffect(() => {
    const list = scroller.current
    const target =
      list?.querySelector<HTMLElement>('[aria-current]') ?? list?.querySelector<HTMLElement>('[tabindex="0"]')
    if (!list || !target) return
    const left = target.offsetLeft - (list.clientWidth - target.offsetWidth) / 2
    const behavior = first.current || reducedMotion() ? 'auto' : 'smooth'
    first.current = false
    if (typeof list.scrollTo === 'function') list.scrollTo({ left: Math.max(0, left), behavior })
    else list.scrollLeft = Math.max(0, left)
    if (list.contains(document.activeElement)) target.focus({ preventScroll: true })
  }, [selectedPly])

  function page(direction: -1 | 1) {
    const list = scroller.current
    if (!list) return
    const by = direction * list.clientWidth * 0.8
    if (typeof list.scrollBy === 'function') list.scrollBy({ left: by, behavior: reducedMotion() ? 'auto' : 'smooth' })
    else list.scrollLeft += by
  }

  const latest = useRef(onSelect)
  latest.current = onSelect
  const select = useCallback((ply: number) => latest.current(ply), [])

  const focusable = moves.some((m) => m.ply === selectedPly) ? selectedPly : (moves[0]?.ply ?? 0)

  return (
    <div className="move-strip">
      <button
        type="button"
        className="button button-secondary move-strip-page"
        aria-label="Rolar a faixa de lances para trás"
        tabIndex={-1}
        onClick={() => page(-1)}
      >
        <Icon name="chevron-left" size={20} />
      </button>
      <ol className="move-strip-list" ref={scroller} aria-label="Faixa de lances">
        {moves.map((move) => (
          <MoveChip
            key={move.ply}
            move={move}
            current={move.ply === selectedPly}
            focusable={move.ply === focusable}
            onSelect={select}
          />
        ))}
      </ol>
      <button
        type="button"
        className="button button-secondary move-strip-page"
        aria-label="Rolar a faixa de lances para a frente"
        tabIndex={-1}
        onClick={() => page(1)}
      >
        <Icon name="chevron-right" size={20} />
      </button>
    </div>
  )
}

interface MoveChipProps {
  move: GameMove
  current: boolean
  focusable: boolean
  onSelect: (ply: number) => void
}

const MoveChip = memo(function MoveChip({ move, current, focusable, onSelect }: MoveChipProps) {
  const mark = markClassOf(move)
  const white = move.color === 'white'
  return (
    <li>
      <button
        type="button"
        className={`move-chip${move.by_user ? ' move-chip-user' : ''}`}
        aria-label={`Lance ${move.move_number} ${white ? 'das brancas' : 'das pretas'}: ${move.san}${mark ? `, ${classInfo(mark).label}` : ''}`}
        aria-current={current ? 'step' : undefined}
        tabIndex={focusable ? 0 : -1}
        title={mark ? classInfo(mark).label : undefined}
        onClick={() => onSelect(move.ply)}
      >
        {white ? (
          <span className="move-chip-number" aria-hidden="true">
            {move.move_number}.
          </span>
        ) : null}
        <span>{move.san}</span>
        {mark && <ClassificationMark classification={mark} />}
      </button>
    </li>
  )
})
