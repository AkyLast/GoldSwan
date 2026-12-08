import type { Classification } from '../api/types'
import { CLASSIFICATIONS } from '../chess'

/** Marca com símbolo e nome (o nome fica só para leitor de tela, salvo com showLabel). */
export function ClassificationMark({
  classification,
  showLabel = false,
}: {
  classification: Classification
  showLabel?: boolean
}) {
  const { symbol, label } = CLASSIFICATIONS[classification]
  return (
    <span className="mark-group">
      <span className={`mark mark-${classification}`} aria-hidden="true" title={label}>
        {symbol}
      </span>
      <span className={showLabel ? undefined : 'visually-hidden'}>{label}</span>
    </span>
  )
}
