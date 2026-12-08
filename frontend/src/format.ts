// Converte as respostas da API nas props de apresentação do Painel.
import type { Color, ErrorStats, OpeningStat, Summary } from './api/types'
import type { Kpi } from './components/KpiGrid'
import type { OpeningRow } from './components/OpeningsTable'
import { gamesLink } from './gameFilters'

/** Abaixo disto a barra de aproveitamento fica vermelha. */
export const LOW_SCORE = 0.4

const COLOR_LABEL: Record<Color, 'Brancas' | 'Pretas'> = { white: 'Brancas', black: 'Pretas' }

export function formatCount(value: number, singular: string, plural: string): string {
  return `${value.toLocaleString('pt-BR')} ${value === 1 ? singular : plural}`
}

export function formatScore(score: number | null): string {
  return score === null ? '—' : `${Math.round(score * 100)}%`
}

export function formatDateTime(iso: string): string {
  return new Date(iso).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' })
}

/** "2025-07" -> "07/2025" */
export function formatMonth(month: string): string {
  return month.split('-').reverse().join('/')
}

export function formatNumber(value: number): string {
  return value.toLocaleString('pt-BR', { maximumFractionDigits: 2 })
}

/** KPI de capivaradas. Sem dados (carregando ou com erro) mostra "—". */
export function toBlunderKpi(errors: ErrorStats | null, color?: Color): Kpi {
  const label = 'Capivaradas por partida'
  if (!errors) return { label, value: '—' }

  const record = color ? errors.by_color[color] : errors.overall
  const perGame = record.blunders.per_game
  return {
    label,
    value: perGame === null ? '—' : formatNumber(perGame),
    note: color
      ? `${formatNumber(errors.by_color[color].analyzed_games)} analisadas com as ${COLOR_LABEL[color].toLowerCase()}`
      : `analisadas ${formatNumber(errors.analyzed_games)} de ${formatNumber(errors.total_games)}`,
  }
}

export const EMPTY_KPIS: Kpi[] = [
  { label: 'Partidas', value: '—' },
  { label: 'Aproveitamento', value: '—' },
  { label: 'Abertura mais jogada', value: '—' },
]

export function toKpis(summary: Summary, color?: Color): Kpi[] {
  const record = color ? summary.by_color[color] : summary
  const { white, black } = summary.by_color
  const opening = record.most_played_opening

  return [
    {
      label: 'Partidas',
      value: record.total.toLocaleString('pt-BR'),
      note: [
        formatCount(record.wins, 'vitória', 'vitórias'),
        formatCount(record.draws, 'empate', 'empates'),
        formatCount(record.losses, 'derrota', 'derrotas'),
      ].join(', '),
    },
    {
      label: 'Aproveitamento',
      value: formatScore(record.score),
      note: color
        ? `com as ${COLOR_LABEL[color].toLowerCase()}`
        : `Brancas ${formatScore(white.score)} · Pretas ${formatScore(black.score)}`,
    },
    {
      label: 'Abertura mais jogada',
      value: opening?.name ?? '—',
      note: opening ? formatCount(opening.games, 'partida', 'partidas') : undefined,
    },
  ]
}

export function toOpeningRows(
  openings: OpeningStat[],
  /** Filtros do Painel, levados para a lista de partidas. */
  filters: { from?: string; time_class?: string } = {},
): OpeningRow[] {
  return openings.map((opening) => ({
    // O contrato garante uma linha por abertura e cor.
    id: `${opening.color}:${opening.name}`,
    name: opening.name,
    href: gamesLink({ opening: opening.name, color: opening.color, ...filters }),
    color: COLOR_LABEL[opening.color],
    games: opening.games,
    score: opening.score * 100,
    tone: opening.score < LOW_SCORE ? 'danger' : 'success',
  }))
}
