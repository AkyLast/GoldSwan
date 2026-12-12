import type { GameDetail } from '../api/types'
import { formatAccuracy, spokenAccuracy } from '../summary'

type Accuracy = NonNullable<GameDetail['game']['accuracy']>

interface GameAccuracyProps {
  accuracy: Accuracy | null | undefined
}

const ITEMS = [
  { key: 'user', label: 'Sua precisão' },
  { key: 'opponent', label: 'Precisão do adversário' },
] as const

export const hasAccuracy = (accuracy: Accuracy | null | undefined) =>
  ITEMS.some((item) => typeof accuracy?.[item.key] === 'number')

export function GameAccuracy({ accuracy }: GameAccuracyProps) {
  const shown = ITEMS.flatMap((item) => {
    const value = accuracy?.[item.key]
    return typeof value === 'number' ? [{ ...item, value }] : []
  })
  if (shown.length === 0) return null
  return (
    <ul className="game-accuracy-list" aria-label="Precisão da partida">
      {shown.map((item) => (
        <li key={item.key} className="game-accuracy-item">
          <span className="game-accuracy-label" aria-hidden="true">
            {item.label}
          </span>
          <strong className="game-accuracy-value" aria-hidden="true">
            {formatAccuracy(item.value)}
          </strong>
          <span className="visually-hidden">{`${item.label}: ${spokenAccuracy(item.value)}`}</span>
        </li>
      ))}
    </ul>
  )
}
