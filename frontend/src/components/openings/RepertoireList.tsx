import { useRef, useState } from 'react'
import { Link } from 'react-router'
import { getRepertoire, removeRepertoireMove, toApiError } from '../../api/client'
import type { Color, PeriodFilters, RepertoireEntry } from '../../api/types'
import { COLOR_NAME } from '../../chess'
import { formatCount } from '../../format'
import { useLiveResource } from '../../hooks/useLiveResource'
import { lineNotation, openingsLink, plyNotation } from '../../openingParams'
import { Card } from '../Card'
import { Loading } from '../Loading'
import { RequestError, useObserveIndex, type IndexProps } from './shared'

interface RepertoireListProps extends IndexProps {
  color: Color
  /** Só para os links: o repertório em si não é filtrado. */
  filters: PeriodFilters
}

/** Todas as marcas de uma cor. Use uma instância por cor (key). */
export function RepertoireList({ color, filters, version, observe }: RepertoireListProps) {
  const resource = useLiveResource(true, color, version, () => getRepertoire(color))
  useObserveIndex(resource.data, observe)
  const data = resource.data

  const [removing, setRemoving] = useState(false)
  const [message, setMessage] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  // O botão clicado some junto com a marca: o foco vai para o resultado.
  const status = useRef<HTMLParagraphElement>(null)

  async function remove(entry: RepertoireEntry, text: string) {
    setRemoving(true)
    setMessage(null)
    setError(null)
    try {
      await removeRepertoireMove(color, entry.line.map((m) => m.uci).join(','))
      setMessage(`Marca removida: ${text}.`)
      resource.reload()
      status.current?.focus()
    } catch (caught) {
      setError(toApiError(caught).message)
    } finally {
      setRemoving(false)
    }
  }

  if (resource.error) {
    return (
      <RequestError
        title="Não foi possível carregar o repertório"
        error={resource.error}
        onRetry={resource.reload}
      />
    )
  }
  if (!data) return <Loading label="Carregando repertório…" variant="list" />

  return (
    <Card title={`Seu repertório de ${COLOR_NAME[color]}`}>
      <p className="support">Vale para todo o histórico, sem filtro de período ou de tempo.</p>
      <p ref={status} tabIndex={-1} role="status">
        {removing ? 'Removendo…' : message}
      </p>
      {error && (
        <p className="text-danger" role="alert">
          {error}
        </p>
      )}
      {data.entries.length === 0 ? (
        <p className="empty">
          Nenhum lance marcado de {COLOR_NAME[color]}. Abra a{' '}
          <Link to={openingsLink({ color, filters, line: [] })}>árvore</Link> e marque os lances que
          você quer jogar.
        </p>
      ) : (
        <ul className="tree-moves" aria-label="Posições marcadas">
          {data.entries.map((entry) => {
            const move = plyNotation(entry.line.length + 1, entry.move.san)
            const path = entry.line.length ? lineNotation(entry.line) : 'Posição inicial'
            return (
              <li key={entry.fen} className="tree-move">
                {entry.opening && <p className="support">{entry.opening.name}</p>}
                <p>{path}</p>
                <p>
                  Lance marcado: <strong>{move}</strong>
                </p>
                <p className="support">
                  Seguiu em {formatCount(entry.followed, 'partida', 'partidas')} · desviou em{' '}
                  {formatCount(entry.deviated, 'partida', 'partidas')}
                </p>
                <div className="tree-move-actions">
                  <Link
                    className="text-action"
                    to={openingsLink({ color, filters, line: entry.line.map((m) => m.uci) })}
                  >
                    Abrir na árvore
                    <span className="visually-hidden">
                      : {path}, {move}
                    </span>
                  </Link>
                  <button
                    type="button"
                    className="button button-link"
                    onClick={() => remove(entry, move)}
                    disabled={removing}
                  >
                    Remover marca
                    <span className="visually-hidden">
                      : {path}, {move}
                    </span>
                  </button>
                </div>
              </li>
            )
          })}
        </ul>
      )}
    </Card>
  )
}
