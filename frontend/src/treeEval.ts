// Avaliação do motor na árvore (etapa 10): textos, selos e escolha dos lances a pedir. Só lógica, sem React.
import type { EvalRules, MoveEval, MoveEvalItem, PositionEval } from './api/types'
import { formatChanceExact } from './chess'
import { advantageText, formatEval, winPercent } from './evaluation'

/** O contrato aceita no máximo 12 lances por chamada. */
export const MAX_EVAL_MOVES = 12

/** Depois disto sem terminar, a tela desiste e oferece tentar de novo (docs/API.md, "Como o front deve usar"). */
export const GIVE_UP_MS = 60_000

/** Intervalo quando a resposta não traz `retry_after_ms`, e piso para não martelar o servidor. */
export const DEFAULT_RETRY_MS = 500
export const MIN_RETRY_MS = 250

export const formatLoss = (loss: number) =>
  loss.toLocaleString('pt-BR', { minimumFractionDigits: 1, maximumFractionDigits: 1 })

/** "0,8 ponto", "1,0 ponto", "2,0 pontos": o plural começa em 2. */
export const formatPoints = (loss: number) => `${formatLoss(loss)} ${loss < 2 ? 'ponto' : 'pontos'}`

export const formatWinPct = formatChanceExact

/** O mesmo `retry_after_ms` do back, limitado por baixo; valor estranho volta ao padrão. */
export function retryDelay(retryAfterMs: number | undefined): number {
  if (typeof retryAfterMs !== 'number' || !Number.isFinite(retryAfterMs)) return DEFAULT_RETRY_MS
  return Math.max(MIN_RETRY_MS, retryAfterMs)
}

/** Os lances visíveis, na ordem da tela, até o teto do contrato. */
export function pickVisible(order: readonly string[], visible: ReadonlySet<string>, cap = MAX_EVAL_MOVES): string[] {
  return order.filter((uci) => visible.has(uci)).slice(0, cap)
}

/** Já tem resposta definitiva: pronto com `loss`, ou sem motor. Pendente ou sem `loss` ainda pode mudar. */
export function isSettledMove(eval_: MoveEval): boolean {
  if (eval_.status === 'unavailable') return true
  return eval_.status === 'ready' && eval_.loss !== null
}

/** O que ainda falta pedir: só os visíveis que não têm resposta definitiva. */
export function unsettledMoves(visible: readonly string[], settled: ReadonlySet<string>): string[] {
  return visible.filter((uci) => !settled.has(uci))
}

export interface MoveSeal {
  kind: 'best' | 'loss' | 'opponent-loss'
  text: string
}

/**
 * O selo de uma perda: "melhor do motor" (`best`) ou "perde X pontos" a partir de `rules.notable_loss`.
 * `loss` é de quem fez o lance: num lance do adversário, perder muito é bom para você e o texto diz isso.
 * Sem `loss` (nulo) ou sem `rules`, sem selo; nenhum número fixo: os limites vêm de `rules`.
 * É a única regra: a coluna Motor e o cartão de melhores lances usam esta função.
 */
export function lossSeal(
  loss: number | null,
  best: boolean | null,
  byUser: boolean,
  rules: EvalRules | null,
): MoveSeal | null {
  if (loss === null || rules === null) return null
  if (best === true) return { kind: 'best', text: 'Melhor do motor' }
  if (loss < rules.notable_loss) return null
  const points = formatPoints(loss)
  return byUser
    ? { kind: 'loss', text: `Perde ${points}` }
    : { kind: 'opponent-loss', text: `O adversário perde ${points}` }
}

/** O selo de um lance da tabela (resposta de /evals). */
export function moveSeal(item: Pick<MoveEvalItem, 'by_user' | 'eval'>, rules: EvalRules | null): MoveSeal | null {
  const { eval: result } = item
  if (result.status !== 'ready') return null
  return lossSeal(result.loss, result.best, item.by_user, rules)
}

export interface EvalText {
  /** "+0,6", "M5", "-M3"; vazio em xeque-mate e afogamento. */
  value: string | null
  /** Em palavras, para leitor de tela e `title`. */
  spoken: string
  /** Chance de vitória do usuário, uma casa. */
  chance: string
}

type Numbers = { cp: number | null; mate: number | null; win_pct: number; terminal?: 'checkmate' | 'stalemate' | null }

/** O texto da avaliação já do ponto de vista do usuário (o back converte; aqui só se escreve). */
export function evalText(numbers: Numbers): EvalText {
  const chance = formatWinPct(numbers.win_pct)
  if (numbers.terminal === 'checkmate' || (numbers.mate === 0 && numbers.terminal !== 'stalemate')) {
    const won = numbers.win_pct >= 50
    return { value: null, spoken: `xeque-mate, ${won ? 'você vence' : 'o adversário vence'}`, chance }
  }
  if (numbers.terminal === 'stalemate') return { value: null, spoken: 'afogamento, empate', chance }
  const value = formatEval({ cp: numbers.cp, mate: numbers.mate })
  const mate = numbers.mate
  const mateText =
    typeof mate === 'number' && mate !== 0
      ? mate > 0
        ? `você dá mate em ${mate}`
        : `você leva mate em ${Math.abs(mate)}`
      : advantageText(winPercent({ cp: numbers.cp, mate: numbers.mate, winPct: numbers.win_pct }) ?? 50)
  return { value, spoken: value ? `${mateText} (${value})` : mateText, chance }
}

/** O que a tela mostra da posição quando o motor não a entrega. */
export const ENGINE_GAVE_UP = 'O motor está demorando. A árvore continua funcionando.'
/** Falha da consulta (rede ou HTTP): não é demora, e dizer "demorando" esconde que algo quebrou. */
export const ENGINE_FAILED = 'Não foi possível consultar o motor. A árvore continua funcionando.'
/** Linha que o servidor não avaliou (o contrato limita a 12 lances por vez). */
export const ENGINE_NOT_ASKED = 'Avaliado quando o lance aparece na tela, até 12 de uma vez'

export function positionRules(position: PositionEval | null | undefined, previous: EvalRules | null): EvalRules | null {
  if (position && position.status !== 'unavailable' && position.rules) return position.rules
  return previous
}
