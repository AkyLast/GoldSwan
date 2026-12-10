import { formatClock, spokenClock } from '../clock'

interface Props {
  /** Tempo restante em milissegundos. */
  ms: number
  /** Nome do lado: "Brancas", "Você", "Bot". */
  label: string
  /** O relógio está correndo (é a vez dele). */
  active?: boolean
  /** Abaixo disso mostra o aviso escrito de pouco tempo. */
  lowMs?: number
}

/** Relógio de xadrez: tempo, de quem é, se corre e o alerta de pouco tempo (escrito, não só cor). */
export function Clock({ ms, label, active = false, lowMs = 20_000 }: Props) {
  const expired = ms <= 0
  const low = !expired && ms < lowMs
  const state = expired ? 'expired' : low ? 'low' : 'normal'
  return (
    <div
      className={`clock clock-${state}${active ? ' clock-active' : ''}`}
      role="timer"
      aria-label={`${label}: ${spokenClock(ms)}${active && !expired ? ', correndo' : ''}`}
    >
      <span className="clock-label" aria-hidden="true">
        {active && !expired ? '▶ ' : ''}
        {label}
      </span>
      <span className="clock-time" aria-hidden="true">
        {formatClock(ms)}
      </span>
      {(low || expired) && (
        <span className="clock-flag" aria-hidden="true">
          {expired ? 'tempo esgotado' : 'pouco tempo'}
        </span>
      )}
    </div>
  )
}
