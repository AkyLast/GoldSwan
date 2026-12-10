import { useEffect, useRef } from 'react'
import type { Ply } from '../../play/rules'

interface Props {
  /** Lances jogados, em ordem. */
  plies: Ply[]
  /** Número do primeiro lance e de quem é a vez na posição inicial (vem do FEN). */
  startNumber: number
  startBlack: boolean
  /** Lance mostrado (0 = posição inicial). */
  cursor: number
  /** Sem ele a lista só mostra os lances (contra o bot). */
  onSelect?: (ply: number) => void
  label?: string
}

interface Row {
  number: number
  white?: { ply: Ply; index: number }
  black?: { ply: Ply; index: number }
}

export function buildRows(plies: Ply[], startNumber: number, startBlack: boolean): Row[] {
  const rows = new Map<number, Row>()
  const offset = startBlack ? 1 : 0
  plies.forEach((ply, index) => {
    const number = startNumber + Math.floor((index + offset) / 2)
    const row = rows.get(number) ?? { number }
    if ((index + offset) % 2 === 0) row.white = { ply, index }
    else row.black = { ply, index }
    rows.set(number, row)
  })
  return [...rows.values()]
}

/** Lista de lances em SAN; clicar leva a posição para aquele lance (tabuleiro livre). */
export function PlyList({ plies, startNumber, startBlack, cursor, onSelect, label = 'Lances' }: Props) {
  const ref = useRef<HTMLOListElement>(null)
  const rows = buildRows(plies, startNumber, startBlack)

  // Mantém o lance atual à vista rolando só a lista (scrollIntoView rolaria a página).
  useEffect(() => {
    const list = ref.current
    const current = list?.querySelector<HTMLElement>('[aria-current]')
    if (!list || !current) return
    const top = current.offsetTop
    if (top < list.scrollTop) list.scrollTop = top
    else if (top + current.offsetHeight > list.scrollTop + list.clientHeight) {
      list.scrollTop = top + current.offsetHeight - list.clientHeight
    }
  }, [cursor, plies.length])

  if (plies.length === 0) return <p className="muted">Nenhum lance ainda.</p>

  const cell = (entry: Row['white'], key: string) => {
    if (!entry) return <span key={key} />
    const current = entry.index + 1 === cursor
    return onSelect ? (
      <button
        key={key}
        type="button"
        className="move"
        aria-current={current ? 'step' : undefined}
        onClick={() => onSelect(entry.index + 1)}
      >
        {entry.ply.san}
      </button>
    ) : (
      <span key={key} className="move move-static" aria-current={current ? 'step' : undefined}>
        {entry.ply.san}
      </span>
    )
  }

  return (
    <ol className="move-list" ref={ref} aria-label={label}>
      {rows.map((row) => (
        <li key={row.number}>
          <span className="move-number">{row.number}.</span>
          {startBlack && row.number === startNumber && !row.white ? <span aria-hidden="true">…</span> : cell(row.white, 'w')}
          {cell(row.black, 'b')}
        </li>
      ))}
    </ol>
  )
}
