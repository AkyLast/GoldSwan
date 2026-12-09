import { Link } from 'react-router'
import { Card } from './Card'

// Props de apresentação, não o formato da API: a integração converte a resposta para este tipo.
export interface OpeningRow {
  id: string
  name: string
  /** Para onde o nome da abertura leva. */
  href?: string
  color: 'Brancas' | 'Pretas'
  games: number
  /** Aproveitamento de 0 a 100. */
  score: number
  /** Cor da barra. Quem decide o que é ruim é quem monta os dados. */
  tone?: 'success' | 'danger'
}

interface OpeningsTableProps {
  openings: OpeningRow[]
  emptyMessage?: string
  /** Observação abaixo da tabela. */
  footnote?: string
}

export function OpeningsTable({
  openings,
  emptyMessage = 'Ainda não há aberturas para mostrar.',
  footnote,
}: OpeningsTableProps) {
  return (
    <Card title="Suas aberturas">
      {openings.length === 0 ? (
        <p className="empty">{emptyMessage}</p>
      ) : (
        // Rola na horizontal em telas estreitas; tabIndex permite rolar pelo teclado.
        <div className="table-scroll" role="region" aria-label="Tabela de aberturas" tabIndex={0}>
          <table className="data-table">
            <thead>
              <tr>
                <th scope="col">Abertura</th>
                <th scope="col">Cor</th>
                <th scope="col">Partidas</th>
                <th scope="col">Aproveitamento</th>
              </tr>
            </thead>
            <tbody>
              {openings.map((opening) => (
                <tr key={opening.id}>
                  <th scope="row">
                    {opening.href ? (
                      <Link className="cell-link" to={opening.href}>
                        {opening.name}
                      </Link>
                    ) : (
                      opening.name
                    )}
                  </th>
                  <td className="muted">{opening.color}</td>
                  <td>{opening.games.toLocaleString('pt-BR')}</td>
                  <td>
                    <ScoreBar score={opening.score} tone={opening.tone} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {footnote && openings.length > 0 && <p className="support">{footnote}</p>}
    </Card>
  )
}

export function ScoreBar({ score, tone = 'success' }: Pick<OpeningRow, 'score' | 'tone'>) {
  const width = Math.min(100, Math.max(0, score))
  return (
    <div className="score">
      <div className="score-track" aria-hidden="true">
        <div className={`score-fill score-fill-${tone}`} style={{ width: `${width}%` }} />
      </div>
      <span className="score-value">{Math.round(score)}%</span>
    </div>
  )
}
