import { describe, expect, it } from 'vitest'
import type { MoveEvalItem } from './api/types'
import {
  GIVE_UP_MS,
  MAX_EVAL_MOVES,
  formatPoints,
  lossSeal,
  evalText,
  formatLoss,
  isSettledMove,
  moveSeal,
  pickVisible,
  retryDelay,
  unsettledMoves,
} from './treeEval'
import { childReady, childPending } from './test/arvoreMotor'

const rules = { best_loss: 0.5, notable_loss: 2 }
const item = (loss: number | null, byUser: boolean, best: boolean | null = false): MoveEvalItem =>
  childReady('e2e4', 'e4', byUser, { loss, best })

describe('moveSeal', () => {
  it('best verdadeiro é "melhor do motor", do usuário ou do adversário', () => {
    expect(moveSeal(item(0, true, true), rules)).toEqual({ kind: 'best', text: 'Melhor do motor' })
    expect(moveSeal(item(0.4, false, true), rules)).toEqual({ kind: 'best', text: 'Melhor do motor' })
  })

  it('o limite é notable_loss, inclusive: 2,0 escreve, 1,9 não', () => {
    expect(moveSeal(item(2, true), rules)).toEqual({ kind: 'loss', text: 'Perde 2,0 pontos' })
    expect(moveSeal(item(1.9, true), rules)).toBeNull()
    expect(moveSeal(item(1.9, true), { best_loss: 0.5, notable_loss: 1.5 })?.text).toBe('Perde 1,9 ponto')
  })

  it('lance do adversário: a perda é dele, o texto diz isso', () => {
    expect(moveSeal(item(8.9, false), rules)).toEqual({ kind: 'opponent-loss', text: 'O adversário perde 8,9 pontos' })
  })

  it('loss nulo, pendente, sem motor ou sem rules: nenhum selo', () => {
    expect(moveSeal(item(null, true, null), rules)).toBeNull()
    expect(moveSeal(childPending('e2e4', 'e4'), rules)).toBeNull()
    expect(moveSeal(item(9, true), null)).toBeNull()
    expect(moveSeal({ by_user: true, eval: { status: 'unavailable', pov: 'white', reason: 'engine_failed', message: 'x' } }, rules)).toBeNull()
  })

  it('best verdadeiro vale mesmo que loss passe do corte (o back decide)', () => {
    expect(moveSeal(item(2.5, true, true), rules)?.kind).toBe('best')
  })
})

describe('evalText', () => {
  it('centipeões: +0,6, e a chance com uma casa', () => {
    const text = evalText({ cp: 60, mate: null, win_pct: 55.6 })
    expect(text.value).toBe('+0,6')
    expect(text.chance).toBe('55,6%')
    expect(text.spoken).toBe('você está melhor (+0,6)')
  })

  it('mate positivo é você dando, negativo é você levando', () => {
    expect(evalText({ cp: null, mate: 5, win_pct: 100 })).toMatchObject({ value: 'M5', spoken: 'você dá mate em 5 (M5)' })
    expect(evalText({ cp: null, mate: -3, win_pct: 0 })).toMatchObject({ value: '-M3', spoken: 'você leva mate em 3 (-M3)' })
  })

  it('xeque-mate (mate 0) depende de win_pct; afogamento é empate; nenhum vira número', () => {
    expect(evalText({ cp: null, mate: 0, win_pct: 100, terminal: 'checkmate' })).toMatchObject({ value: null, spoken: 'xeque-mate, você vence' })
    expect(evalText({ cp: null, mate: 0, win_pct: 0, terminal: 'checkmate' })).toMatchObject({ value: null, spoken: 'xeque-mate, o adversário vence' })
    expect(evalText({ cp: 0, mate: null, win_pct: 50, terminal: 'stalemate' })).toMatchObject({ value: null, spoken: 'afogamento, empate' })
  })
})

describe('lossSeal: a regra única do selo (coluna Motor e cartão de melhores lances)', () => {
  it('abaixo de notable_loss nada é escrito, nem para quem não é o melhor', () => {
    expect(lossSeal(1.1, false, true, rules)).toBeNull()
    expect(lossSeal(0.8, false, true, rules)).toBeNull()
    expect(lossSeal(1.9, false, false, rules)).toBeNull()
  })

  it('a partir de notable_loss escreve a perda de quem jogou', () => {
    expect(lossSeal(2.4, false, true, rules)).toEqual({ kind: 'loss', text: 'Perde 2,4 pontos' })
    expect(lossSeal(2.4, false, false, rules)).toEqual({ kind: 'opponent-loss', text: 'O adversário perde 2,4 pontos' })
  })

  it('best verdadeiro é "melhor do motor" mesmo com perda; sem loss ou sem rules, nada', () => {
    expect(lossSeal(0.4, true, true, rules)).toEqual({ kind: 'best', text: 'Melhor do motor' })
    expect(lossSeal(0, true, false, rules)?.kind).toBe('best')
    expect(lossSeal(null, true, true, rules)).toBeNull()
    expect(lossSeal(5, false, true, null)).toBeNull()
  })

  it('o corte vem de rules', () => {
    expect(lossSeal(1.1, false, true, { best_loss: 0.5, notable_loss: 1 })?.text).toBe('Perde 1,1 ponto')
    expect(lossSeal(1.1, false, true, { best_loss: 0.5, notable_loss: 1.2 })).toBeNull()
  })
})

describe('formatPoints', () => {
  it('o plural começa em 2', () => {
    expect(formatPoints(0.8)).toBe('0,8 ponto')
    expect(formatPoints(1)).toBe('1,0 ponto')
    expect(formatPoints(1.9)).toBe('1,9 ponto')
    expect(formatPoints(2)).toBe('2,0 pontos')
    expect(formatPoints(8.9)).toBe('8,9 pontos')
  })
})

describe('escolha dos lances a pedir', () => {
  const order = Array.from({ length: 20 }, (_, i) => `m${i}`)

  it('pickVisible respeita a ordem da tela e o teto de 12', () => {
    const visible = new Set(order)
    expect(pickVisible(order, visible)).toEqual(order.slice(0, MAX_EVAL_MOVES))
    expect(MAX_EVAL_MOVES).toBe(12)
    expect(pickVisible(order, new Set(['m7', 'm2', 'm5']))).toEqual(['m2', 'm5', 'm7'])
    expect(pickVisible(order, new Set(['zz']))).toEqual([])
  })

  it('unsettledMoves tira o que já tem resposta definitiva e guarda a ordem', () => {
    expect(unsettledMoves(['a', 'b', 'c'], new Set(['b']))).toEqual(['a', 'c'])
    expect(unsettledMoves(['a'], new Set(['a']))).toEqual([])
  })

  it('isSettledMove: pronto com loss e sem motor valem; pendente e loss nulo, não', () => {
    expect(isSettledMove(item(1, true).eval)).toBe(true)
    expect(isSettledMove(item(null, true, null).eval)).toBe(false)
    expect(isSettledMove(childPending('a', 'a').eval)).toBe(false)
    expect(isSettledMove({ status: 'unavailable', pov: 'white', reason: 'engine_failed', message: 'x' })).toBe(true)
  })

  it('retryDelay respeita o back, com piso, e volta ao padrão se o valor for estranho', () => {
    expect(retryDelay(500)).toBe(500)
    expect(retryDelay(1500)).toBe(1500)
    expect(retryDelay(10)).toBe(250)
    expect(retryDelay(undefined)).toBe(500)
    expect(retryDelay(Number.NaN)).toBe(500)
    expect(GIVE_UP_MS).toBe(60_000)
  })

  it('formatLoss usa vírgula e uma casa', () => {
    expect(formatLoss(2)).toBe('2,0')
    expect(formatLoss(8.9)).toBe('8,9')
  })
})
