import { useId, useRef, useState } from 'react'
import { fenProblem } from '../../play/rules'

const MAX_FEN = 100

interface FenPanelProps {
  /** FEN da posição mostrada. */
  fen: string
  /** Chamado com a FEN já validada: a partida recomeça dali. */
  onUse: (fen: string) => void
}

const normalize = (text: string) => text.trim().replace(/\s+/g, ' ')

function problemOf(candidate: string): string | null {
  const wrong = candidate.length > MAX_FEN ? 'FEN longa demais' : fenProblem(candidate)
  return wrong ? `FEN inválida: ${wrong}.` : null
}

/** Copiar a FEN da posição mostrada e começar de uma FEN colada, validada pelas mesmas regras da URL. */
export function FenPanel({ fen, onUse }: FenPanelProps) {
  const id = useId()
  const own = useRef<HTMLInputElement>(null)
  const pasted = useRef<HTMLInputElement>(null)
  const [copied, setCopied] = useState<{ text: string; fen: string } | null>(null)
  const [text, setText] = useState('')
  const [problem, setProblem] = useState<string | null>(null)

  async function copy() {
    try {
      if (!navigator.clipboard) throw new Error('sem área de transferência')
      await navigator.clipboard.writeText(fen)
      setCopied({ text: 'FEN copiada.', fen })
    } catch {
      own.current?.focus()
      setCopied({ text: 'Não deu para copiar sozinho: o texto está selecionado, use Ctrl+C.', fen })
    }
  }

  async function paste() {
    let clip = ''
    try {
      if (!navigator.clipboard) throw new Error('sem área de transferência')
      clip = normalize(await navigator.clipboard.readText())
    } catch {
      setProblem('Não deu para ler a área de transferência: cole a FEN no campo com Ctrl+V.')
      pasted.current?.focus()
      return
    }
    setText(clip)
    setProblem(clip === '' ? 'A área de transferência está vazia.' : problemOf(clip))
    pasted.current?.focus()
  }

  function use() {
    const candidate = normalize(text)
    if (candidate === '') {
      setProblem('Cole uma FEN no campo primeiro.')
      pasted.current?.focus()
      return
    }
    const wrong = problemOf(candidate)
    if (wrong) {
      setProblem(wrong)
      return
    }
    setProblem(null)
    setText('')
    onUse(candidate)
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
        {copied?.fen === fen ? copied.text : ''}
      </p>

      <label className="field" htmlFor={`${id}-paste`}>
        Começar de uma posição (FEN)
        <input
          id={`${id}-paste`}
          ref={pasted}
          value={text}
          spellCheck={false}
          autoComplete="off"
          aria-invalid={problem !== null}
          aria-describedby={problem ? `${id}-problem` : undefined}
          onChange={(event) => {
            setText(event.target.value)
            setProblem(null)
          }}
          onKeyDown={(event) => {
            if (event.key === 'Enter' && text.trim() !== '') use()
          }}
        />
      </label>
      <div className="button-row">
        <button type="button" className="button button-secondary" onClick={() => void paste()}>
          Colar FEN
        </button>
        <button type="button" className="button" onClick={use}>
          Usar esta posição
        </button>
      </div>
      <p id={`${id}-problem`} role="status" className="text-danger">
        {problem}
      </p>
      <p className="support">Usar uma posição recomeça o tabuleiro livre dali; os lances atuais saem.</p>
    </div>
  )
}
