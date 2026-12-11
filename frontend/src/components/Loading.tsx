import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'

export type LoadingVariant = 'lines' | 'list' | 'table' | 'cards' | 'review' | 'board' | 'game' | 'game-summary'

const SHAPES: Record<Exclude<LoadingVariant, 'game' | 'game-summary'>, string[]> = {
  lines: ['w60', 'w90', 'w75'],
  list: ['row', 'row', 'row', 'row', 'row'],
  table: ['head', 'line', 'line', 'line', 'line', 'line', 'line', 'line'],
  cards: ['card', 'card', 'card', 'card'],
  review: ['board', 'panel', 'panel'],
  board: ['board'],
}

const LoadingRegistry = createContext<((delta: number) => void) | null>(null)

/**
 * Uma única região de status por página: as telas com vários carregamentos (o Painel tem sete)
 * anunciariam cada um. Dentro do provedor os esqueletos ficam fora do leitor de tela.
 */
export function LoadingStatus({ children }: { children: ReactNode }) {
  const [count, setCount] = useState(0)
  const register = useCallback((delta: number) => setCount((n) => n + delta), [])
  return (
    <LoadingRegistry.Provider value={register}>
      {children}
      <div className="visually-hidden" role="status">
        {count > 0 ? 'Carregando…' : ''}
      </div>
    </LoadingRegistry.Provider>
  )
}

export function Loading({ label, variant = 'lines' }: { label: string; variant?: LoadingVariant }) {
  const register = useContext(LoadingRegistry)
  useEffect(() => {
    if (!register) return
    register(1)
    return () => register(-1)
  }, [register])
  return (
    <div className={variant === 'game-summary' ? 'loading loading-game loading-game-summary' : `loading loading-${variant}`} role={register ? undefined : 'status'} aria-hidden={register ? true : undefined}>
      <span className="visually-hidden">{label}</span>
      {variant === 'game' || variant === 'game-summary' ? <GameShapes summary={variant === 'game-summary'} /> : <Shapes variant={variant} />}
    </div>
  )
}

function Shapes({ variant }: { variant: Exclude<LoadingVariant, 'game' | 'game-summary'> }) {
  return (
    <div className="loading-shapes" aria-hidden="true">
      {SHAPES[variant].map((shape, index) => (
        <span key={index} className={`skeleton skeleton-${shape}`} />
      ))}
    </div>
  )
}

/** A forma da revisão: tabuleiro com barra e faixa à esquerda, três cartões à direita. */
function GameShapes({ summary }: { summary: boolean }) {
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
        {summary ? (
          <>
            <div className="card">
              <span className="skeleton skeleton-w90" />
              <span className="skeleton skeleton-w60" />
            </div>
            <div className="card">
              <span className="skeleton skeleton-phase" />
              <span className="skeleton skeleton-phase" />
              <span className="skeleton skeleton-phase" />
            </div>
            <div className="card">
              <span className="skeleton skeleton-card-text" />
            </div>
          </>
        ) : (
          <>
            <div className="card">
              <span className="skeleton skeleton-chart" />
            </div>
            <div className="card">
              <span className="skeleton skeleton-card-text" />
            </div>
            <div className="card">
              <span className="skeleton skeleton-card-text" />
            </div>
          </>
        )}
      </div>
    </div>
  )
}
