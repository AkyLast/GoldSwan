import { classInfo } from '../classes'

export function ClassGlyph({ classification, large = false }: { classification: string; large?: boolean }) {
  const { id, symbol, label, seal, smallSeal } = classInfo(classification)
  if (seal && (large || smallSeal)) {
    return (
      <img
        className={`mark-seal mark-seal-${id}`}
        src={seal.small}
        srcSet={`${seal.small} 1x, ${seal.large} 2x`}
        width={24}
        height={24}
        alt=""
        aria-hidden="true"
        title={label}
      />
    )
  }
  return (
    <span className={`mark mark-${id}`} aria-hidden="true" title={label}>
      {symbol}
    </span>
  )
}
