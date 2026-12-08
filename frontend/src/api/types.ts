// Tipos das respostas descritas em docs/API.md. Mudou o contrato, mude aqui.

export type Color = 'white' | 'black'
export type TimeClass = 'bullet' | 'blitz' | 'rapid' | 'daily'

export interface Health {
  status: 'ok'
  username: string | null
}

export interface SyncProgress {
  months_total: number | null
  months_done: number
  current_month: string | null
  games_added: number
  games_ignored: number
}

export interface SyncError {
  code: 'user_not_found' | 'rate_limited' | 'chesscom_unavailable' | 'internal_error'
  message: string
}

export interface SyncStatus {
  state: 'idle' | 'running' | 'completed' | 'failed'
  started_at: string | null
  finished_at: string | null
  progress: SyncProgress | null
  error: SyncError | null
  last_success_at: string | null
}

export interface GameRecord {
  total: number
  wins: number
  draws: number
  losses: number
  /** De 0 a 1; null quando total é 0. */
  score: number | null
  most_played_opening: { name: string; games: number } | null
}

export interface Summary extends GameRecord {
  by_color: Record<Color, GameRecord>
}

export interface OpeningStat {
  name: string
  eco: string | null
  color: Color
  games: number
  wins: number
  draws: number
  losses: number
  score: number
}

export interface Openings {
  openings: OpeningStat[]
}

export interface PeriodFilters {
  /** AAAA-MM-DD */
  from?: string
  to?: string
  time_class?: TimeClass
}

export interface OpeningFilters extends PeriodFilters {
  color?: Color
  group_by?: 'family' | 'variation'
  min_games?: number
  limit?: number
}
