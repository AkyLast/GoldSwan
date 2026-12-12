import { classInfo } from '../classes'
import { ClassGlyph } from './ClassGlyph'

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
  const { label } = classInfo(classification)
  return (
    <span className="mark-group">
      <ClassGlyph classification={classification} large={showLabel} />
      <span className={showLabel ? undefined : 'visually-hidden'}>{label}</span>
    </span>
  )
}
