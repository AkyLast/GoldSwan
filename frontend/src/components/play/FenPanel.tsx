import { useId, useRef, useState } from 'react'
import { fenProblem } from '../../play/rules'

const MAX_FEN = 100

interface FenPanelProps {
  /** FEN da posição mostrada. */
  fen: string
  /** Chamado com a FEN já validada: a partida recomeça dali. */
  onUse: (fen: string) => void
}

/** Copiar a FEN da posição mostrada e começar de uma FEN colada, validada pelas mesmas regras da URL. */
export function FenPanel({ fen, onUse }: FenPanelProps) {
  const id = useId()
  const own = useRef<HTMLInputElement>(null)
  const pasted = useRef<HTMLInputElement>(null)
  const [copied, setCopied] = useState<string | null>(null)
  const [problem, setProblem] = useState<string | null>(null)

  async function copy() {
    try {
      if (!navigator.clipboard) throw new Error('sem área de transferência')
      await navigator.clipboard.writeText(fen)
      setCopied('FEN copiada.')
    } catch {
      own.current?.focus()
      setCopied('Não deu para copiar sozinho: o texto está selecionado, use Ctrl+C.')
    }
  }

  function apply(text: string) {
    const candidate = text.trim().replace(/\s+/g, ' ')
    if (candidate === '') {
      setProblem('Cole uma FEN no campo primeiro.')
      return
    }
    const wrong = candidate.length > MAX_FEN ? 'FEN longa demais' : fenProblem(candidate)
    if (wrong) {
      setProblem(`FEN inválida: ${wrong}.`)
      return
    }
    setProblem(null)
    if (pasted.current) pasted.current.value = ''
    onUse(candidate)
  }

  async function paste() {
    const field = pasted.current
    if (!field) return
    if (field.value.trim() === '') {
      try {
        field.value = (await navigator.clipboard?.readText()) ?? ''
      } catch {
        field.value = ''
      }
    }
    apply(field.value)
    if (field.value.trim() === '') field.focus()
  }

  return (
    <div className="fen-panel">
      <label className="field" htmlFor={`${id}-own`}>
        FEN da posição mostrada
        <input id={`${id}-own`} ref={own} readOnly value={fen} onFocus={(event) => event.currentTarget.select()} />
      </label>
      <div className="button-row">
        <button type="button" className="button button-secondary" onClick={() => void copy()}>
          Copiar FEN
        </button>
      </div>
      <p role="status" className="support">
        {copied}
      </p>

      <label className="field" htmlFor={`${id}-paste`}>
        Começar de uma posição (FEN)
        <input
          id={`${id}-paste`}
          ref={pasted}
          spellCheck={false}
          autoComplete="off"
          aria-invalid={problem !== null}
          aria-describedby={problem ? `${id}-problem` : undefined}
          onChange={() => setProblem(null)}
          onKeyDown={(event) => {
            if (event.key === 'Enter') void paste()
          }}
        />
      </label>
      <div className="button-row">
        <button type="button" className="button button-secondary" onClick={() => void paste()}>
          Colar FEN
        </button>
      </div>
      <p id={`${id}-problem`} role="status" className="text-danger">
        {problem}
      </p>
      <p className="support">Colar uma posição recomeça o tabuleiro livre dali; os lances atuais saem.</p>
    </div>
  )
}
