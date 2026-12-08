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

// Etapa 2: análise e erros

export type Phase = 'opening' | 'middlegame' | 'endgame'

export interface AnalysisStatus {
  state: 'idle' | 'running' | 'stopping' | 'stopped' | 'completed' | 'failed'
  started_at: string | null
  finished_at: string | null
  params: { limit: number; time_class: TimeClass | null; retry_failed: boolean } | null
  progress: { games_total: number; games_done: number; games_failed: number } | null
  error: { code: 'engine_not_found' | 'engine_failed' | 'internal_error'; message: string } | null
  engine: { available: boolean; version: string | null; depth: number }
  /** Sem análise e sem falha registrada, de qualquer controle de tempo. */
  pending_games: number
}

export interface AnalysisParams {
  /** De 1 a 10000. */
  limit?: number
  time_class?: TimeClass
}

export interface ErrorCount {
  count: number
  /** null quando não há partidas analisadas. */
  per_game: number | null
}

export interface MoveErrors {
  user_moves: number
  inaccuracies: ErrorCount
  mistakes: ErrorCount
  blunders: ErrorCount
}

export interface ErrorStats {
  total_games: number
  analyzed_games: number
  failed_games: number
  /** Perda mínima, em pontos de chance de vitória, de cada classificação. */
  thresholds: { inaccuracy: number; mistake: number; blunder: number }
  overall: MoveErrors
  by_phase: Record<Phase, MoveErrors>
  by_color: Record<Color, MoveErrors & { analyzed_games: number }>
}
