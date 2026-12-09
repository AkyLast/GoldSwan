// Filtros de partidas na URL, com os mesmos nomes da API (GET /api/games).
import type { GameFilters } from './api/types'

const ALLOWED = {
  color: ['white', 'black'],
  result: ['win', 'draw', 'loss'],
  time_class: ['bullet', 'blitz', 'rapid', 'daily'],
  opening_group: ['family', 'variation'],
  analyzed: ['true', 'false'],
} as const

const DATE = /^\d{4}-\d{2}-\d{2}$/

/** Lê os filtros da URL, ignorando valores que a API não aceita. */
export function readGameFilters(params: URLSearchParams): GameFilters {
  const filters: Record<string, string | boolean> = {}
  for (const [name, values] of Object.entries(ALLOWED)) {
    const value = params.get(name)
    if (value && (values as readonly string[]).includes(value)) filters[name] = value
  }
  if (filters.analyzed !== undefined) filters.analyzed = filters.analyzed === 'true'
  for (const name of ['from', 'to'] as const) {
    const value = params.get(name)
    if (value && DATE.test(value)) filters[name] = value
  }
  const opening = params.get('opening')
  if (opening) filters.opening = opening
  else delete filters.opening_group
  const opponent = params.get('opponent')?.slice(0, 50)
  if (opponent) filters.opponent = opponent
  return filters as GameFilters
}

/** "De" depois de "Até": a API recusa. As datas são AAAA-MM-DD, então o texto já ordena. */
export function isPeriodInverted({ from, to }: { from?: string; to?: string }): boolean {
  return Boolean(from && to && from > to)
}

/** Link para a lista de partidas já filtrada. */
export function gamesLink(filters: Partial<Record<keyof GameFilters, string>>): string {
  const query = new URLSearchParams()
  for (const [name, value] of Object.entries(filters)) {
    if (value) query.set(name, value)
  }
  return `/partidas?${query}`
}
