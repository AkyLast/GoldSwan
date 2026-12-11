import type { Color } from '../api/types'
import {
  advantageText,
  flipEval,
  formatEval,
  hasEval,
  winPercent,
  type EvalInput,
} from '../evaluation'
import { formatChance } from '../chess'

export type EvalBarStatus = 'ready' | 'pending' | 'unavailable'

interface EvalBarProps extends EvalInput {
  /** Cor do usuário: ela fica embaixo (ou à esquerda, na versão horizontal). */
  orientation: Color
  /** De quem é o ponto de vista dos números recebidos; o back guarda sempre pelas brancas. */
  pov?: Color
  /** 'pending' enquanto o motor calcula; 'unavailable' sem motor ou sem avaliação. */
  status?: EvalBarStatus
  /** 'auto': vertical e, em telas estreitas, horizontal fina; os outros fixam o desenho. */
  layout?: 'auto' | 'vertical' | 'horizontal'
  /** Mostra o texto "chance de vitória 56%" junto da barra. */
  showChance?: boolean
}

/**
 * Barra de avaliação. Sempre do ponto de vista da cor do usuário: a cor dele ocupa a parte
 * de baixo, cresce quando ele está melhor e o número ("+0,6", "M5") é o dele.
 * Só apresenta: quem a usa decide de onde vêm os números.
 */
export function EvalBar({
  orientation,
  pov = 'white',
  status = 'ready',
  layout = 'auto',
  showChance = true,
  cp,
  mate,
  winPct,
}: EvalBarProps) {
  const className = `eval-bar-wrap eval-bar-${layout}`
  const view = pov === orientation ? { cp, mate, winPct } : flipEval({ cp, mate, winPct })
  const percent = status === 'ready' && hasEval(view) ? winPercent(view) : null

  if (percent === null) {
    const pending = status === 'pending'
    const text = pending ? 'Calculando…' : 'Sem avaliação'
    return (
      <div
        className={className}
        role={pending ? 'status' : 'img'}
        aria-label={pending ? 'Avaliação da posição: calculando' : 'Avaliação da posição: indisponível'}
      >
        <div
          className={`eval-bar eval-bar-${orientation} eval-bar-neutral${pending ? ' eval-bar-pending' : ''}`}
          aria-hidden="true"
        />
        {showChance && (
          <span className="eval-bar-caption" aria-hidden="true">
            {text}
          </span>
        )}
      </div>
    )
  }

  const rounded = Math.round(percent)
  const value = formatEval(view)
  const side = percent >= 50 ? 'fill' : 'track'
  const spoken = `${advantageText(percent)}${value ? ` (${value})` : ''}, chance de vitória ${rounded}%`

  return (
    <div className={className}>
      <div
        className={`eval-bar eval-bar-${orientation}`}
        role="meter"
        aria-label="Avaliação da posição, do seu ponto de vista"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={rounded}
        aria-valuetext={spoken}
        style={{ ['--eval-pct' as string]: `${percent}%` }}
      >
        <div className="eval-bar-fill" />
        {value && (
          <span className={`eval-bar-value eval-bar-value-${side}`} aria-hidden="true">
            {value}
          </span>
        )}
      </div>
      {showChance && (
        <span className="eval-bar-caption" aria-hidden="true">
          chance de vitória {formatChance(rounded)}
        </span>
      )}
    </div>
  )
}
