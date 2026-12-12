import { readFileSync } from 'node:fs'
import { useLayoutEffect } from 'react'
import { act, render, waitFor } from '@testing-library/react'
import { Chess } from 'chess.js'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { Board } from './components/Board'

beforeEach(() => {
  vi.spyOn(Element.prototype, 'getBoundingClientRect').mockReturnValue(new DOMRect(0, 0, 50, 50))
})

afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  window.localStorage.clear()
})

const LINE = ['e4', 'e5', 'Nf3', 'Nc6']
const chess = new Chess()
const steps = LINE.map((san) => {
  const played = chess.move(san)
  return { fen: chess.fen(), to: played.to, before: played.before }
})

const badge = () => document.querySelector<HTMLElement>('.board-badge')!
const hidden = () => badge().classList.contains('board-badge-arriving')
const pieces = () => [...document.querySelectorAll<HTMLElement>('[data-piece]')]
const moving = () => pieces().filter((piece) => piece.style.transition)
const shown = () => pieces().map((piece) => `${piece.dataset.piece}-${piece.id.slice(-2)}`).sort().join()
const expected = (fen: string) =>
  new Chess(fen)
    .board()
    .flat()
    .flatMap((piece) => (piece ? [`${piece.color}${piece.type.toUpperCase()}-${piece.square}`] : []))
    .sort()
    .join()
const arrived = (fen: string) => moving().length === 0 && shown() === expected(fen)
const pause = (ms: number) => act(() => new Promise<void>((done) => void setTimeout(done, ms)))

const view = (step: number, arriving = true) => (
  <Board
    fen={steps[step].fen}
    orientation="white"
    label="Posição"
    badge={{ square: steps[step].to, classification: 'mistake', arriving }}
  />
)

function watchEarlyBadge(fen: () => string) {
  const early: string[] = []
  const look = () => {
    if (!hidden() && !arrived(fen())) early.push(`${badge().dataset.square}`)
  }
  const observer = new MutationObserver(look)
  observer.observe(document.body, { subtree: true, childList: true, attributes: true })
  return { early, stop: () => observer.disconnect() }
}

function AtCommit({ onCommit }: { onCommit: () => void }) {
  useLayoutEffect(onCommit)
  return null
}

describe('selo da classe e a chegada da peça', () => {
  it('nasce escondido no mesmo render que troca o lance, para frente e para trás', async () => {
    const { rerender } = render(view(1))
    await waitFor(() => expect(hidden()).toBe(false))
    for (const step of [2, 3, 2, 1]) {
      rerender(view(step))
      expect(hidden()).toBe(true)
      await waitFor(() => expect(hidden()).toBe(false), { timeout: 2000 })
      expect(arrived(steps[step].fen)).toBe(true)
    }
  })

  it('não aparece em nenhum estado do tabuleiro antes de a peça chegar, mesmo com cliques rápidos', async () => {
    let current = 0
    const { rerender } = render(view(current))
    await waitFor(() => expect(hidden()).toBe(false))
    const watch = watchEarlyBadge(() => steps[current].fen)
    let moved = false
    const go = async (step: number, wait: number) => {
      current = step
      rerender(view(step))
      await pause(wait)
      moved ||= moving().length > 0
    }
    for (const [step, wait] of [[1, 100], [0, 0], [1, 60], [2, 0], [1, 200], [3, 30], [2, 500]]) await go(step, wait)
    await waitFor(() => expect(hidden()).toBe(false), { timeout: 2000 })
    watch.stop()
    expect(moved).toBe(true)
    expect(watch.early).toEqual([])
    expect(arrived(steps[2].fen)).toBe(true)
  })

  it('espera a posição nova mesmo antes de a biblioteca pôr a transição na peça', async () => {
    vi.restoreAllMocks()
    const { rerender } = render(view(1))
    await waitFor(() => expect(hidden()).toBe(false))
    rerender(view(2))
    await pause(150)
    expect(moving()).toEqual([])
    expect(shown()).toBe(expected(steps[1].fen))
    expect(hidden()).toBe(true)
    await waitFor(() => expect(hidden()).toBe(false), { timeout: 2000 })
    expect(arrived(steps[2].fen)).toBe(true)
  })

  it('abrindo direto no lance aparece sem precisar de movimento', async () => {
    render(view(3))
    await waitFor(() => expect(hidden()).toBe(false))
    expect(moving()).toEqual([])
  })

  it('na vista de antes aparece na hora', () => {
    const { rerender } = render(view(1, false))
    expect(hidden()).toBe(false)
    rerender(view(2, false))
    expect(hidden()).toBe(false)
  })

  it('com movimento reduzido também nasce escondido e aparece sem esperar animação', async () => {
    vi.stubGlobal('matchMedia', (query: string) => ({ matches: query.includes('reduced-motion'), media: query, addEventListener() {}, removeEventListener() {} }))
    const early: number[] = []
    let current = 1
    const tree = () => (
      <>
        {view(current)}
        <AtCommit
          onCommit={() => {
            if (!hidden() && !arrived(steps[current].fen)) early.push(current)
          }}
        />
      </>
    )
    const { rerender } = render(tree())
    await waitFor(() => expect(hidden()).toBe(false))
    for (const step of [2, 3, 2]) {
      current = step
      rerender(tree())
      await waitFor(() => expect(hidden()).toBe(false), { timeout: 200 })
      expect(moving()).toEqual([])
      expect(arrived(steps[step].fen)).toBe(true)
    }
    expect(early).toEqual([])
  })

  it('o estilo esconde o selo só enquanto a peça está a caminho', () => {
    const css = readFileSync(`${process.cwd()}/src/styles/games.css`, 'utf8')
    expect(css).toMatch(/^\.board-badge-arriving\s*\{\s*visibility:\s*hidden;\s*\}/m)
  })
})
