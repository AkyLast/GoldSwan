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

// Etapa 3: partidas e tabuleiro

export type Result = 'win' | 'draw' | 'loss'
export type Classification = 'inaccuracy' | 'mistake' | 'blunder'
export type GameAnalysisStatus = 'pending' | 'queued' | 'analyzing' | 'done' | 'failed'

export interface GameItem {
  id: number
  url: string
  end_time: string
  color: Color
  opponent: string
  user_rating: number | null
  opponent_rating: number | null
  result: Result
  time_class: TimeClass
  time_control: string
  rated: boolean
  eco: string | null
  opening_name: string
  opening_family: string
  analysis_status: GameAnalysisStatus
  /** Só dos lances do usuário; null quando a partida não está analisada. */
  errors: { inaccuracies: number; mistakes: number; blunders: number } | null
}

export interface GamesPage {
  total: number
  limit: number
  offset: number
  games: GameItem[]
}

export interface GameFilters extends PeriodFilters {
  color?: Color
  result?: Result
  /** Nome exato, como em /api/stats/openings. */
  opening?: string
  opening_group?: 'family' | 'variation'
  analyzed?: boolean
  opponent?: string
  limit?: number
  offset?: number
}

export interface MoveRef {
  san: string
  uci: string
}

export interface Evaluation {
  cp: number | null
  mate: number | null
}

/** Sem análise, todos os campos de avaliação vêm null. */
export interface GameMove {
  ply: number
  move_number: number
  color: Color
  by_user: boolean
  san: string
  uci: string
  fen_before: string
  fen_after: string
  phase: Phase
  eval_before: Evaluation | null
  eval_after: Evaluation | null
  best: MoveRef | null
  /** Do ponto de vista de quem fez o lance, de 0 a 100. */
  win_chance_before: number | null
  win_chance_after: number | null
  win_chance_loss: number | null
  classification: Classification | null
  /** Do ponto de vista do usuário: é a série do gráfico. */
  user_win_chance_after: number | null
}

export interface GameDetail {
  game: GameItem
  engine: { version: string; depth: number } | null
  thresholds: ErrorStats['thresholds']
  moves: GameMove[]
}

export interface GameAnalysisRequest {
  game_id: number
  analysis_status: 'queued' | 'analyzing' | 'done'
  analysis: AnalysisStatus
}

export interface WorstMove {
  game: {
    id: number
    url: string
    end_time: string
    color: Color
    opponent: string
    result: Result
    time_class: TimeClass
    opening_name: string
  }
  ply: number
  move_number: number
  phase: Phase
  classification: Classification
  fen_before: string
  played: MoveRef
  best: MoveRef | null
  win_chance_before: number
  win_chance_after: number
  win_chance_loss: number
}

export interface WorstMoves {
  thresholds: ErrorStats['thresholds']
  moves: WorstMove[]
}

export interface WorstMovesFilters extends PeriodFilters {
  color?: Color
  phase?: Phase
  classification?: Classification
  limit?: number
}
