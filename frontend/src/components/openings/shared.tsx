import { useEffect } from 'react'
import type { Indexed, ResultCount } from '../../api/types'
import type { ApiError } from '../../api/client'
import { formatCount, formatScore } from '../../format'
import { SEALS } from '../../sealImages'
import { Notice } from '../Notice'

export const OPENINGS_PAGE_SIZE = 20

/** O que cada visão recebe para acompanhar o preenchimento. */
export interface IndexProps {
  version: number
  observe: (index: Indexed['index']) => void
}

/** Repassa o `index` de uma resposta para o acompanhamento. */
export function useObserveIndex(data: Indexed | null, observe: IndexProps['observe']) {
  useEffect(() => {
    if (data) observe(data.index)
  }, [data, observe])
}

export function RequestError({
  title,
  error,
  onRetry,
}: {
  title: string
  error: ApiError
  onRetry: () => void
}) {
  return (
    <Notice title={title} tone="danger">
      <p>{error.message}</p>
      <button type="button" className="button button-secondary" onClick={onRetry}>
        Tentar de novo
      </button>
    </Notice>
  )
}

export function resultsText({ wins, draws, losses }: Pick<ResultCount, 'wins' | 'draws' | 'losses'>): string {
  return [
    formatCount(wins, 'vitória', 'vitórias'),
    formatCount(draws, 'empate', 'empates'),
    formatCount(losses, 'derrota', 'derrotas'),
  ].join(', ')
}

export function ResultBar({ wins, draws, losses }: Pick<ResultCount, 'wins' | 'draws' | 'losses'>) {
  const total = wins + draws + losses
  const share = (value: number) => (total === 0 ? 0 : (value / total) * 100)
  return (
    <div className="result-bar">
      <span className="visually-hidden">{resultsText({ wins, draws, losses })}</span>
      <span className="result-track" aria-hidden="true">
        <span className="wdl-win" style={{ width: `${share(wins)}%` }} />
        <span className="wdl-draw" style={{ width: `${share(draws)}%` }} />
        <span className="wdl-loss" style={{ width: `${share(losses)}%` }} />
      </span>
      <span className="result-numbers" aria-hidden="true">
        <span>{wins} V</span>
        <span>{draws} E</span>
        <span>{losses} D</span>
      </span>
    </div>
  )
}

export function recordText(record: ResultCount & { score: number | null }): string {
  return [
    formatCount(record.games, 'partida', 'partidas'),
    resultsText(record),
    `aproveitamento ${formatScore(record.score)}`,
  ].join(' · ')
}

export function TheoryBadge({ inTheory }: { inTheory: boolean }) {
  return (
    <span className={inTheory ? 'badge' : 'badge badge-neutral'}>
      {inTheory && (
        <img
          className="badge-seal"
          src={SEALS.book.small}
          srcSet={`${SEALS.book.small} 1x, ${SEALS.book.large} 2x`}
          width={16}
          height={16}
          alt=""
          aria-hidden="true"
        />
      )}
      {inTheory ? 'Na base' : 'Fora da base'}
    </span>
  )
}

export function Pagination({
  page,
  pages,
  onPage,
  label,
}: {
  page: number
  pages: number
  /** `replace`: troca a entrada do histórico (correção do endereço, não uma navegação). */
  onPage: (page: number, replace?: boolean) => void
  label: string
}) {
  // Página além da última (endereço antigo ou digitado): vai para a última, sem empilhar histórico.
  const beyond = page > pages
  useEffect(() => {
    if (beyond) onPage(pages, true)
    // `onPage` muda a cada render da tela; o que importa é a página sair do intervalo.
  }, [beyond, pages])
  if (pages <= 1 && page === 1) return null
  page = Math.min(page, pages)
  return (
    <nav className="pagination" aria-label={label}>
      <button
        type="button"
        className="button button-secondary"
        onClick={() => onPage(Math.max(1, Math.min(page - 1, pages)))}
        disabled={page <= 1}
      >
        Anterior
      </button>
      <span className="muted">
        Página {page} de {pages}
      </span>
      <button
        type="button"
        className="button button-secondary"
        onClick={() => onPage(page + 1)}
        disabled={page >= pages}
      >
        Próxima
      </button>
    </nav>
  )
}
