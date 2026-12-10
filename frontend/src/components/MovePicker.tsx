import { useState, type FormEvent } from 'react'
import type { MoveRef } from '../api/types'

interface Props {
  /** Lances legais da vez de quem joga; cada promoção aparece uma vez por peça (e8=Q, e8=N...). */
  legal: MoveRef[]
  /** Sem poder jogar agora (vez do bot, lance em andamento): o botão não envia. */
  blocked: boolean
  onPlay: (uci: string) => void
  label?: string
}

/** Alternativa ao tabuleiro para quem usa teclado: escolhe o lance e confirma (não envia ao escolher). */
export function MovePicker({ legal, blocked, onPlay, label = 'Seu lance' }: Props) {
  const [chosen, setChosen] = useState('')
  const uci = legal.some((move) => move.uci === chosen) ? chosen : ''

  function submit(event: FormEvent) {
    event.preventDefault()
    if (!uci || blocked) return
    onPlay(uci)
    setChosen('')
  }

  return (
    <form className="other-move" onSubmit={submit}>
      <label className="field">
        {label}
        <select value={uci} onChange={(e) => setChosen(e.target.value)}>
          <option value="">Escolha…</option>
          {legal.map((move) => (
            <option key={move.uci} value={move.uci}>
              {move.san}
            </option>
          ))}
        </select>
      </label>
      {/* aria-disabled, não disabled: o botão não pode sumir do foco do teclado ao enviar. */}
      <button type="submit" className="button" aria-disabled={!uci || blocked}>
        Jogar este lance
      </button>
    </form>
  )
}
