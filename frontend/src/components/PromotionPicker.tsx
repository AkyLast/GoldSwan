import { useEffect, useRef, type KeyboardEvent } from 'react'
import type { Color } from '../api/types'

export type PromotionPiece = 'q' | 'r' | 'b' | 'n'

/** Ordem do seletor: da peça mais usada à menos usada (a subpromoção é rara, mas legal). */
export const PROMOTION_PIECES: { piece: PromotionPiece; name: string; white: string; black: string }[] = [
  { piece: 'q', name: 'Dama', white: '♕', black: '♛' },
  { piece: 'r', name: 'Torre', white: '♖', black: '♜' },
  { piece: 'b', name: 'Bispo', white: '♗', black: '♝' },
  { piece: 'n', name: 'Cavalo', white: '♘', black: '♞' },
]

interface Props {
  /** Cor de quem promove (muda o desenho da peça). */
  color: Color
  /** Peças permitidas (as que o jogo tem como lance legal). */
  allowed: PromotionPiece[]
  onChoose: (piece: PromotionPiece) => void
  onCancel: () => void
}

/**
 * Escolha da peça de promoção: aparece sobre o tabuleiro, leva o foco para a dama e só aceita
 * a escolha ou o cancelamento (Esc, "Cancelar" ou clique fora). Setas movem o foco entre as peças.
 */
export function PromotionPicker({ color, allowed, onChoose, onCancel }: Props) {
  const root = useRef<HTMLDivElement>(null)
  const options = PROMOTION_PIECES.filter((option) => allowed.includes(option.piece))

  useEffect(() => {
    root.current?.querySelector<HTMLButtonElement>('button')?.focus()
  }, [])

  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === 'Escape') {
      event.stopPropagation()
      onCancel()
      return
    }
    const buttons = [...(root.current?.querySelectorAll<HTMLButtonElement>('button') ?? [])]
    const at = buttons.indexOf(document.activeElement as HTMLButtonElement)
    if (event.key === 'Tab') {
      // O foco fica preso no seletor enquanto ele estiver aberto.
      event.preventDefault()
      const next = (at + (event.shiftKey ? -1 : 1) + buttons.length) % buttons.length
      buttons[next]?.focus()
    } else if (event.key === 'ArrowRight' || event.key === 'ArrowDown') {
      event.preventDefault()
      buttons[(at + 1) % buttons.length]?.focus()
    } else if (event.key === 'ArrowLeft' || event.key === 'ArrowUp') {
      event.preventDefault()
      buttons[(at - 1 + buttons.length) % buttons.length]?.focus()
    }
  }

  return (
    <div className="promotion-backdrop" onClick={onCancel}>
      <div
        ref={root}
        className="promotion-picker"
        role="dialog"
        aria-modal="true"
        aria-label="Escolha a peça da promoção"
        onKeyDown={onKeyDown}
        onClick={(event) => event.stopPropagation()}
      >
        <p className="promotion-title">Promover o peão a:</p>
        <div className="promotion-options">
          {options.map((option) => (
            <button
              key={option.piece}
              type="button"
              className="promotion-option"
              onClick={() => onChoose(option.piece)}
            >
              <span className="promotion-glyph" aria-hidden="true">
                {color === 'white' ? option.white : option.black}
              </span>
              <span>{option.name}</span>
            </button>
          ))}
        </div>
        <button type="button" className="button button-secondary promotion-cancel" onClick={onCancel}>
          Cancelar
        </button>
      </div>
    </div>
  )
}
