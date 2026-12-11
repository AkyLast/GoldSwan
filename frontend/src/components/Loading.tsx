export type LoadingVariant = 'lines' | 'list' | 'table' | 'cards' | 'review' | 'board' | 'game'

const SHAPES: Record<Exclude<LoadingVariant, 'game'>, string[]> = {
  lines: ['w60', 'w90', 'w75'],
  list: ['row', 'row', 'row', 'row', 'row'],
  table: ['head', 'line', 'line', 'line', 'line', 'line', 'line', 'line'],
  cards: ['card', 'card', 'card', 'card'],
  review: ['board', 'panel', 'panel'],
  board: ['board'],
}

export function Loading({ label, variant = 'lines' }: { label: string; variant?: LoadingVariant }) {
  return (
    <div className={`loading loading-${variant}`} role="status">
      <span className="visually-hidden">{label}</span>
      {variant === 'game' ? <GameShapes /> : <Shapes variant={variant} />}
    </div>
  )
}

function Shapes({ variant }: { variant: Exclude<LoadingVariant, 'game'> }) {
  return (
    <div className="loading-shapes" aria-hidden="true">
      {SHAPES[variant].map((shape, index) => (
        <span key={index} className={`skeleton skeleton-${shape}`} />
      ))}
    </div>
  )
}

/** A forma da revisão: tabuleiro com barra e faixa à esquerda, três cartões à direita. */
function GameShapes() {
  return (
    <div className="game-layout" aria-hidden="true">
      <div className="card game-board">
        <div className="board-with-eval">
          <span className="skeleton skeleton-evalbar" />
          <div className="board-slot">
            <span className="skeleton skeleton-board" />
          </div>
        </div>
        <span className="skeleton skeleton-line" />
        <span className="skeleton skeleton-strip" />
        <span className="skeleton skeleton-controls" />
        <span className="skeleton skeleton-controls" />
        <span className="skeleton skeleton-w60" />
      </div>
      <div className="game-side">
        <div className="card">
          <span className="skeleton skeleton-chart" />
        </div>
        <div className="card">
          <span className="skeleton skeleton-card-text" />
        </div>
        <div className="card">
          <span className="skeleton skeleton-card-text" />
        </div>
      </div>
    </div>
  )
}
