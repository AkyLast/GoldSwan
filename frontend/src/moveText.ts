import type { GameMove } from './api/types'

const MINUS = '−'

const oneDecimal = (value: number) => value.toLocaleString('pt-BR', { minimumFractionDigits: 1, maximumFractionDigits: 1 })

function chanceSentence(move: GameMove): string | null {
  const { win_chance_before: before, win_chance_after: after } = move
  if (before === null || after === null) return null
  const subject = move.by_user ? 'Sua chance de vitória' : 'A chance de vitória do adversário'
  const delta = Math.round((after - before) * 10) / 10
  if (delta < 0) return `${subject} caiu de ${oneDecimal(before)}% para ${oneDecimal(after)}% (${MINUS}${oneDecimal(-delta)}).`
  if (delta > 0) return `${subject} subiu de ${oneDecimal(before)}% para ${oneDecimal(after)}% (+${oneDecimal(delta)}).`
  return `${subject} ficou em ${oneDecimal(after)}%.`
}

function mateSentence(move: GameMove): string | null {
  const mate = move.eval_after?.mate
  if (typeof mate !== 'number') return null
  if (mate === 0) return 'Este lance dá xeque-mate.'
  const forMover = mate > 0 === (move.color === 'white')
  const moves = Math.abs(mate)
  if (forMover) return `Com este lance, ${move.by_user ? 'você' : 'o adversário'} tem mate em ${moves}.`
  return `Depois deste lance, ${move.by_user ? 'o adversário' : 'você'} tem mate em ${moves}.`
}

function bestSentence(move: GameMove): string | null {
  if (!move.best) return null
  if (move.best.uci === move.uci) {
    if (move.move_class === 'great' && typeof move.second_margin === 'number') {
      return `Foi o único lance bom: o segundo melhor perdia ${oneDecimal(move.second_margin)} pontos de chance.`
    }
    return 'Foi o melhor lance segundo o motor.'
  }
  return `O melhor era ${move.best.san}.`
}

function sacrificeSentence(move: GameMove): string | null {
  return move.is_sacrifice ? 'Foi um sacrifício que o motor aprova.' : null
}

export function moveSentences(move: GameMove): string[] {
  return [chanceSentence(move), mateSentence(move), sacrificeSentence(move), bestSentence(move)].filter(
    (sentence): sentence is string => sentence !== null,
  )
}

export interface ArrowLegend {
  best: boolean
  bad: boolean
}

export function arrowLegendText({ best, bad }: ArrowLegend): string | null {
  if (best && bad) return 'Seta verde: melhor lance. Seta vermelha: lance jogado.'
  if (best) return 'Seta verde: melhor lance.'
  if (bad) return 'Seta vermelha: lance jogado.'
  return null
}

export function arrowSpokenText(move: GameMove, { best, bad }: ArrowLegend): string | null {
  const parts: string[] = []
  if (best && move.best) parts.push(`verde, melhor lance ${move.best.san}`)
  if (bad) parts.push(`vermelha, lance jogado ${move.san}`)
  return parts.length ? `Setas no tabuleiro: ${parts.join('; ')}.` : null
}
