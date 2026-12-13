import { memo, useEffect, useMemo, useRef } from 'react'
import type { GameMove } from '../api/types'
import { classInfo, markClassOf } from '../classes'
import { useStableCallback } from '../hooks/useStableCallback'
import { ClassificationMark } from './ClassificationMark'

interface MoveListProps {
  moves: GameMove[]
  selectedPly: number
  onSelect: (ply: number) => void
}

export function MoveList({ moves, selectedPly, onSelect }: MoveListProps) {
  const ref = useRef<HTMLOListElement>(null)

  // Mantém o lance atual visível rolando só a lista (scrollIntoView rolaria a página).
  useEffect(() => {
    const list = ref.current
    const current = list?.querySelector<HTMLElement>('[aria-current]')
    if (!list || !current) return
    const top = current.offsetTop
    if (top < list.scrollTop) list.scrollTop = top
    else if (top + current.offsetHeight > list.scrollTop + list.clientHeight) {
      list.scrollTop = top + current.offsetHeight - list.clientHeight
    }
  }, [selectedPly])

  const rows = useMemo(
    () =>
      [...new Set(moves.map((m) => m.move_number))].map((number) => ({
        number,
        white: moves.find((m) => m.move_number === number && m.color === 'white'),
        black: moves.find((m) => m.move_number === number && m.color === 'black'),
      })),
    [moves],
  )
  const select = useStableCallback((ply: number) => onSelect(ply))

  return (
    <ol className="move-list" ref={ref} aria-label="Lances">
      {rows.map(({ number, white, black }) => (
        <MoveRow
          key={number}
          number={number}
          white={white}
          black={black}
          current={white?.ply === selectedPly || black?.ply === selectedPly ? selectedPly : null}
          onSelect={select}
        />
      ))}
    </ol>
  )
}

interface MoveRowProps {
  number: number
  white: GameMove | undefined
  black: GameMove | undefined
  current: number | null
  onSelect: (ply: number) => void
}

const MoveRow = memo(function MoveRow({ number, white, black, current, onSelect }: MoveRowProps) {
  return (
    <li>
      <span className="move-number">{number}.</span>
      {[white, black].map((move, index) => {
        if (!move) return <span key={index} />
        const mark = markClassOf(move)
        return (
          <button
            key={index}
            type="button"
            className={`move${move.by_user ? ' move-user' : ''}`}
            aria-current={move.ply === current ? 'step' : undefined}
            title={mark ? classInfo(mark).label : undefined}
            onClick={() => onSelect(move.ply)}
          >
            {move.san}
            {mark && (
              <>
                {' '}
                <ClassificationMark classification={mark} />
              </>
            )}
          </button>
        )
      })}
    </li>
  )
})
