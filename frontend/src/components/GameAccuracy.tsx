import { Link, type LinkProps } from 'react-router'
import type { GameDetail } from '../api/types'
import { formatAccuracy, spokenAccuracy } from '../summary'

type Accuracy = NonNullable<GameDetail['game']['accuracy']>

type GameAccuracyProps = { accuracy: Accuracy | null | undefined } & Pick<LinkProps, 'to' | 'state' | 'onClick'>

const ITEMS = [
  { key: 'user', short: 'você', spoken: 'Sua precisão' },
  { key: 'opponent', short: 'adversário', spoken: 'Precisão do adversário' },
] as const

export const hasAccuracy = (accuracy: Accuracy | null | undefined) =>
  ITEMS.some((item) => typeof accuracy?.[item.key] === 'number')

export function GameAccuracy({ accuracy, to, state, onClick }: GameAccuracyProps) {
  const shown = ITEMS.flatMap((item) => {
    const value = accuracy?.[item.key]
    return typeof value === 'number' ? [{ ...item, value }] : []
  })
  if (shown.length === 0) return null
  const spoken = shown.map((item) => `${item.spoken}: ${spokenAccuracy(item.value)}`).join('. ')
  return (
    <Link
      className="game-accuracy"
      to={to}
      replace
      state={state}
      onClick={onClick}
      aria-label={`${spoken}. Como é calculada: abre a aba Resumo`}
    >
      <span className="game-accuracy-title">Precisão</span>
      {shown.map((item) => (
        <span key={item.key} className="game-accuracy-item">
          {item.short} <strong>{formatAccuracy(item.value)}</strong>
        </span>
      ))}
    </Link>
  )
}
