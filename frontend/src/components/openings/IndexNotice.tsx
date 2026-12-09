import type { IndexStatus } from '../../api/types'
import { formatCount, formatNumber } from '../../format'
import { Notice } from '../Notice'

export function IndexNotice({ index }: { index: IndexStatus | null }) {
  if (!index) return null
  const { state, total_games: total, pending_games: pending } = index
  if (state === 'idle' && pending === 0) return null

  if (state === 'running') {
    const done = total - pending
    return (
      <Notice title="Preparando suas aberturas…">
        <progress
          className="sync-progress"
          aria-label="Preparo das aberturas"
          max={total || 1}
          value={done}
        />
        <p>
          {formatNumber(done)} de {formatCount(total, 'partida', 'partidas')} prontas. Os números
          abaixo são parciais e se atualizam sozinhos.
        </p>
      </Notice>
    )
  }

  return (
    <Notice
      title={state === 'failed' ? 'O preparo das aberturas parou por erro' : 'Números parciais'}
      tone={state === 'failed' ? 'danger' : 'info'}
    >
      <p>
        {pending === 1
          ? '1 partida ainda está fora da árvore.'
          : `${formatNumber(pending)} partidas ainda estão fora da árvore.`}
        {state === 'failed' && ' O preparo é retomado quando o servidor for reiniciado.'}
      </p>
    </Notice>
  )
}
