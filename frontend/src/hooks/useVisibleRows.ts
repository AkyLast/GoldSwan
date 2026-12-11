import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { MAX_EVAL_MOVES, pickVisible } from '../treeEval'

/** Espera a rolagem assentar antes de pedir os lances novos ao servidor. */
const SETTLE_MS = 250

/**
 * Quais linhas (lances) estão na tela, na ordem de cima para baixo, até `cap`.
 * Sem IntersectionObserver (navegador antigo), vale o começo da lista. O resultado só muda depois que a rolagem assenta.
 */
export function useVisibleRows(order: readonly string[], cap = MAX_EVAL_MOVES) {
  const supported = typeof IntersectionObserver !== 'undefined'
  const [seen, setSeen] = useState<ReadonlySet<string>>(new Set())
  const observer = useRef<IntersectionObserver | null>(null)
  const elements = useRef(new Map<string, Element>())
  const refs = useRef(new Map<string, (element: Element | null) => void>())

  useEffect(() => {
    if (!supported) return
    const watcher = new IntersectionObserver(
      (entries) => {
        setSeen((current) => {
          const next = new Set(current)
          for (const entry of entries) {
            const uci = (entry.target as HTMLElement).dataset.evalUci
            if (!uci) continue
            if (entry.isIntersecting) next.add(uci)
            else next.delete(uci)
          }
          return next
        })
      },
      { rootMargin: '120px 0px' },
    )
    observer.current = watcher
    elements.current.forEach((element) => watcher.observe(element))
    return () => {
      watcher.disconnect()
      observer.current = null
    }
  }, [supported])

  /** `ref` da linha do lance `uci`; a mesma função a cada render, para o React não a chamar de novo. */
  const rowRef = useCallback((uci: string) => {
    let ref = refs.current.get(uci)
    if (!ref) {
      ref = (element) => {
        const previous = elements.current.get(uci)
        if (previous && previous !== element) observer.current?.unobserve(previous)
        if (element) {
          ;(element as HTMLElement).dataset.evalUci = uci
          elements.current.set(uci, element)
          observer.current?.observe(element)
        } else {
          elements.current.delete(uci)
          setSeen((current) => {
            if (!current.has(uci)) return current
            const next = new Set(current)
            next.delete(uci)
            return next
          })
        }
      }
      refs.current.set(uci, ref)
    }
    return ref
  }, [])

  const target = useMemo(
    () => (supported ? pickVisible(order, seen, cap) : order.slice(0, cap)),
    [supported, order, seen, cap],
  )
  const targetKey = target.join(',')
  const [settled, setSettled] = useState(targetKey)
  useEffect(() => {
    if (targetKey === settled) return
    const timer = setTimeout(() => setSettled(targetKey), SETTLE_MS)
    return () => clearTimeout(timer)
  }, [targetKey, settled])

  // Só lances desta posição: depois de mudar de linha, o que sobrou da anterior nunca vai ao servidor.
  const visible = useMemo(() => (settled ? settled.split(',').filter((uci) => order.includes(uci)) : []), [settled, order])
  return { visible, rowRef }
}
