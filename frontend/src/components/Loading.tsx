export type LoadingVariant = 'lines' | 'list' | 'table' | 'cards' | 'review' | 'board'

const SHAPES: Record<LoadingVariant, string[]> = {
  lines: ['w60', 'w90', 'w75'],
  list: ['row', 'row', 'row', 'row', 'row'],
  table: ['head', 'line', 'line', 'line', 'line', 'line', 'line', 'line'],
  cards: ['card', 'card', 'card', 'card'],
  review: ['board', 'panel', 'panel'],
  board: ['board'],
}

export function Loading({ label, variant = 'lines' }: { label: string; variant?: LoadingVariant }) {
  return (
    <div className={`loading loading-${variant}`} role="status" aria-busy="true">
      <span className="visually-hidden">{label}</span>
      <div className="loading-shapes" aria-hidden="true">
        {SHAPES[variant].map((shape, index) => (
          <span key={index} className={`skeleton skeleton-${shape}`} />
        ))}
      </div>
    </div>
  )
}
