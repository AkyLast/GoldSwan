import type { Color } from '../api/types'
import {
  advantageText,
  flipEval,
  formatEval,
  hasEval,
  winPercent,
  type EvalInput,
} from '../evaluation'
import { formatChance, formatChanceExact } from '../chess'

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
  /** Escreve a chance como veio (até uma casa, "51,7%") em vez de arredondá-la. */
  precise?: boolean
  /** Fim de partida no tabuleiro: a legenda diz "xeque-mate" ou "afogamento" no lugar da chance. */
  terminal?: 'checkmate' | 'stalemate' | null
}

const TERMINAL_LABEL = { checkmate: 'Xeque-mate', stalemate: 'Afogamento' } as const

function terminalOutcome(percent: number): string {
  if (percent >= 100) return 'você vence'
  if (percent <= 0) return 'o adversário vence'
  return 'empate'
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
  precise = false,
  terminal = null,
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
  const chance = precise ? formatChanceExact(percent) : formatChance(rounded)
  const label = terminal ? TERMINAL_LABEL[terminal] : null
  const spoken = label
    ? `${label.toLowerCase()}, ${terminalOutcome(percent)}, chance de vitória ${chance}`
    : `${advantageText(percent)}${value ? ` (${value})` : ''}, chance de vitória ${chance}`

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
        <span className={`eval-bar-caption${label ? ' eval-bar-caption-terminal' : ''}`} aria-hidden="true">
          {label ?? `chance de vitória ${chance}`}
        </span>
      )}
    </div>
  )
}
