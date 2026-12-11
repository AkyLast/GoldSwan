import { useEffect, useRef } from 'react'
import type { GameMove } from '../api/types'
import { classInfo, markClassOf } from '../classes'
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

  const numbers = [...new Set(moves.map((m) => m.move_number))]

  return (
    <ol className="move-list" ref={ref} aria-label="Lances">
      {numbers.map((number) => (
        <li key={number}>
          <span className="move-number">{number}.</span>
          {(['white', 'black'] as const).map((color) => {
            const move = moves.find((m) => m.move_number === number && m.color === color)
            if (!move) return <span key={color} />
            const mark = markClassOf(move)
            return (
              <button
                key={color}
                type="button"
                className={`move${move.by_user ? ' move-user' : ''}`}
                aria-current={move.ply === selectedPly ? 'step' : undefined}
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
      ))}
    </ol>
  )
}
