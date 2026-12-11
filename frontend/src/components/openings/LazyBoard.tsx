import { useEffect, useRef, useState } from 'react'
import type { Color } from '../../api/types'
import { Board } from '../Board'

interface LazyBoardProps {
  fen: string
  orientation: Color
  label: string
}

/** Miniatura que só monta o tabuleiro quando chega perto da tela: a lista pode ter 50 cartões. */
export function LazyBoard({ fen, orientation, label }: LazyBoardProps) {
  const ref = useRef<HTMLDivElement>(null)
  const [near, setNear] = useState(typeof IntersectionObserver === 'undefined')

  useEffect(() => {
    const element = ref.current
    if (near || !element) return
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          setNear(true)
          observer.disconnect()
        }
      },
      { rootMargin: '200px' },
    )
    observer.observe(element)
    return () => observer.disconnect()
  }, [near])

  return (
    <div ref={ref} className="lazy-board">
      {near && <Board fen={fen} orientation={orientation} label={label} compact />}
    </div>
  )
}
