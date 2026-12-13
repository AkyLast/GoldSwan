import { Link, type LinkProps } from 'react-router'
import type { Accuracy, GameItem } from '../api/types'
import { formatAccuracy, spokenAccuracy } from '../summary'

type GameAccuracyProps = { accuracy: Accuracy | null | undefined } & Pick<LinkProps, 'to' | 'state' | 'onClick'>

const ITEMS = [
  { key: 'user', short: 'você', spoken: 'Sua precisão' },
  { key: 'opponent', short: 'adversário', spoken: 'Precisão do adversário' },
] as const

const shownItems = (accuracy: Accuracy | null | undefined) =>
  ITEMS.flatMap((item) => {
    const value = accuracy?.[item.key]
    return typeof value === 'number' ? [{ ...item, value }] : []
  })

const spokenItems = (items: ReturnType<typeof shownItems>) =>
  items.map((item) => `${item.spoken}: ${spokenAccuracy(item.value)}`).join('. ')

export const hasAccuracy = (accuracy: Accuracy | null | undefined) => shownItems(accuracy).length > 0

function AccuracyText({ items }: { items: ReturnType<typeof shownItems> }) {
  return items.map((item) => (
    <span key={item.key} className="game-accuracy-item">
      {item.short} <strong>{formatAccuracy(item.value)}</strong>
    </span>
  ))
}

export function ListAccuracy({ game }: { game: Pick<GameItem, 'analysis_status' | 'accuracy'> }) {
  if (game.analysis_status !== 'done' || game.accuracy === undefined) return null
  const shown = shownItems(game.accuracy)
  if (game.accuracy !== null && shown.length === 0) return null
  return (
    <span className="game-precision">
      <span className="visually-hidden">{shown.length > 0 ? `${spokenItems(shown)}.` : 'Precisão indisponível.'}</span>
      <span className="game-precision-line" aria-hidden="true">
        <span>Precisão</span>
        {shown.length > 0 ? <AccuracyText items={shown} /> : <span>—</span>}
      </span>
    </span>
  )
}

export function GameAccuracy({ accuracy, to, state, onClick }: GameAccuracyProps) {
  const shown = shownItems(accuracy)
  if (shown.length === 0) return null
  const spoken = spokenItems(shown)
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
      <AccuracyText items={shown} />
    </Link>
  )
}
