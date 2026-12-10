import { useId, useRef, useState } from 'react'

/** PGN para copiar: caixa de texto selecionável e botão que usa a área de transferência quando existe. */
export function PgnExport({ pgn }: { pgn: string }) {
  const id = useId()
  const area = useRef<HTMLTextAreaElement>(null)
  const [status, setStatus] = useState<string | null>(null)

  async function copy() {
    try {
      if (!navigator.clipboard) throw new Error('sem área de transferência')
      await navigator.clipboard.writeText(pgn)
      setStatus('PGN copiado.')
    } catch {
      // Sem permissão ou fora de HTTPS: seleciona o texto para a pessoa copiar com Ctrl+C.
      area.current?.focus()
      area.current?.select()
      setStatus('Não deu para copiar sozinho: o texto está selecionado, use Ctrl+C.')
    }
  }

  return (
    <details className="pgn-export">
      <summary>Exportar PGN</summary>
      <label htmlFor={id} className="field pgn-field">
        PGN da partida
        <textarea id={id} ref={area} readOnly rows={6} value={pgn} onFocus={(e) => e.currentTarget.select()} />
      </label>
      <div className="button-row">
        <button type="button" className="button button-secondary" onClick={() => void copy()}>
          Copiar PGN
        </button>
      </div>
      <p role="status" className="support">
        {status}
      </p>
    </details>
  )
}
