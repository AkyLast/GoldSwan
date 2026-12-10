// Relógio de xadrez como função pura do tempo: quem usa decide quando olhar (setInterval, testes com tempo falso).
import type { Color } from '../api/types'

export interface ClockState {
  whiteMs: number
  blackMs: number
  incrementMs: number
  /** De quem corre o tempo agora; nulo com o relógio parado (partida acabou). */
  running: Color | null
  /** Momento (ms) em que o tempo de `running` começou a correr. */
  since: number
}

export function startClock(minutes: number, incrementSeconds: number, now: number): ClockState {
  const ms = minutes * 60_000
  return { whiteMs: ms, blackMs: ms, incrementMs: incrementSeconds * 1000, running: null, since: now }
}

/** Tempo que resta a cada lado agora (desconta o que já correu de quem está jogando). */
export function remaining(clock: ClockState, now: number): { white: number; black: number } {
  const spent = clock.running ? Math.max(0, now - clock.since) : 0
  return {
    white: Math.max(0, clock.whiteMs - (clock.running === 'white' ? spent : 0)),
    black: Math.max(0, clock.blackMs - (clock.running === 'black' ? spent : 0)),
  }
}

/**
 * `mover` jogou e já são `played` lances na partida. Os dois primeiros não gastam tempo nem dão incremento:
 * o relógio das brancas começa a correr quando as pretas fazem o primeiro lance. Depois, desconta o tempo
 * gasto, soma o incremento e passa a vez.
 */
export function afterMove(clock: ClockState, mover: Color, now: number, played: number): ClockState {
  if (played === 1) return clock
  if (played === 2) return { ...clock, running: 'white', since: now }
  if (clock.running !== mover) return clock
  const left = remaining(clock, now)
  const mine = left[mover] + clock.incrementMs
  return {
    ...clock,
    whiteMs: mover === 'white' ? mine : left.white,
    blackMs: mover === 'black' ? mine : left.black,
    running: mover === 'white' ? 'black' : 'white',
    since: now,
  }
}

/** Para o relógio guardando o que restava. */
export function stopClock(clock: ClockState, now: number): ClockState {
  const left = remaining(clock, now)
  return { ...clock, whiteMs: left.white, blackMs: left.black, running: null, since: now }
}

/** Quem estourou o tempo, se alguém. */
export function flagged(clock: ClockState, now: number): Color | null {
  if (!clock.running) return null
  return remaining(clock, now)[clock.running] <= 0 ? clock.running : null
}
