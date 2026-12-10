import { classInfo } from '../classes'

/**
 * Marca com símbolo e nome (o nome fica só para leitor de tela, salvo com showLabel).
 * Aceita qualquer texto: uma classe que o app não conhece aparece neutra.
 */
export function ClassificationMark({
  classification,
  showLabel = false,
}: {
  classification: string
  showLabel?: boolean
}) {
  const { id, symbol, label } = classInfo(classification)
  return (
    <span className="mark-group">
      <span className={`mark mark-${id}`} aria-hidden="true" title={label}>
        {symbol}
      </span>
      <span className={showLabel ? undefined : 'visually-hidden'}>{label}</span>
    </span>
  )
}
