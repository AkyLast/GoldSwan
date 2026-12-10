// Avaliação da posição para a barra: do número do motor ao texto e à porcentagem do usuário.
/** A mesma curva do back (ADR-003): chance de vitória, de 0 a 100, a partir de centipeões. */
export function winChanceFromCp(cp: number): number {
  return 100 / (1 + Math.exp(-0.00368208 * cp))
}

/** O que o motor (ou o back) diz da posição; mate positivo = mate a favor do lado da avaliação. */
export interface EvalInput {
  cp?: number | null
  mate?: number | null
  winPct?: number | null
}

const clamp = (value: number, low = 0, high = 100) => Math.min(high, Math.max(low, value))

/** Há alguma avaliação utilizável? */
export function hasEval({ cp, mate, winPct }: EvalInput): boolean {
  return [cp, mate, winPct].some((value) => typeof value === 'number' && Number.isFinite(value))
}

/** Chance de vitória (0 a 100) de quem está na avaliação; mate decide, depois win_pct, depois cp. */
export function winPercent({ cp, mate, winPct }: EvalInput): number | null {
  if (typeof mate === 'number' && Number.isFinite(mate) && mate !== 0) return mate > 0 ? 100 : 0
  if (typeof winPct === 'number' && Number.isFinite(winPct)) return clamp(winPct)
  if (typeof cp === 'number' && Number.isFinite(cp)) return winChanceFromCp(cp)
  return null
}

/**
 * A avaliação vista pelo outro lado: centipeões e mate trocam de sinal, a chance vira 100 - x.
 * Dá para a barra mostrar sempre o ponto de vista da cor do usuário.
 */
export function flipEval({ cp, mate, winPct }: EvalInput): EvalInput {
  return {
    cp: typeof cp === 'number' ? -cp : cp,
    mate: typeof mate === 'number' ? -mate : mate,
    winPct: typeof winPct === 'number' ? 100 - winPct : winPct,
  }
}

/** "+0,6", "-1,2", "0,0", "M5" (mate a favor em 5) e "-M3" (mate contra em 3). */
export function formatEval({ cp, mate }: EvalInput): string | null {
  if (typeof mate === 'number' && Number.isFinite(mate) && mate !== 0) {
    return mate > 0 ? `M${mate}` : `-M${Math.abs(mate)}`
  }
  if (typeof cp === 'number' && Number.isFinite(cp)) {
    return (cp / 100).toLocaleString('pt-BR', {
      minimumFractionDigits: 1,
      maximumFractionDigits: 1,
      signDisplay: 'exceptZero',
    })
  }
  return null
}

/** Quem está melhor, para o leitor de tela. */
export function advantageText(percent: number): string {
  if (percent >= 65) return 'você está bem melhor'
  if (percent >= 55) return 'você está melhor'
  if (percent > 45) return 'posição equilibrada'
  if (percent > 35) return 'o adversário está melhor'
  return 'o adversário está bem melhor'
}
