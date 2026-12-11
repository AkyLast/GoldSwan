import type {
  AnalysisParams,
  AnalysisStatus,
  ErrorStats,
  GameAnalysisRequest,
  GameDetail,
  GameFilters,
  GamesPage,
  Health,
  Color,
  Deviations,
  DeviationsQuery,
  IndexStatus,
  OpeningFilters,
  OpeningRanking,
  Position,
  PositionGames,
  PositionGamesQuery,
  PositionEvals,
  PositionEvalsQuery,
  PositionQuery,
  RankingQuery,
  RepertoireList,
  RepertoireMark,
  Openings,
  PeriodFilters,
  Summary,
  SyncStatus,
  WorstMoves,
  WorstMovesFilters,
  AttemptBody,
  PuzzleAttempt,
  PuzzleDetail,
  PuzzleList,
  PuzzleListQuery,
  TrainingMap,
  TrainingQueue,
  TrainingStats,
  GenerateBody,
  GenerateResult,
  Tip,
  TipFeedback,
  TipsBatches,
  TipsList,
  TipsStatus,
  TipsSummary,
  TimeClass,
} from './types'

export type ApiErrorCode =
  | 'not_found'
  | 'game_not_found'
  | 'method_not_allowed'
  | 'user_not_configured'
  | 'sync_in_progress'
  | 'analysis_in_progress'
  | 'engine_not_found'
  | 'puzzle_not_found'
  | 'illegal_move'
  | 'tip_not_found'
  | 'batch_not_found'
  | 'llm_not_configured'
  | 'tips_in_progress'
  | 'summary_empty'
  | 'summary_changed'
  | 'send_confirmation_required'
  | 'invalid_parameter'
  | 'forbidden_host'
  | 'forbidden_origin'
  | 'internal_error'
  /** Não vem do back: sem resposta, ou resposta fora do contrato. */
  | 'unreachable'

export class ApiError extends Error {
  readonly code: ApiErrorCode

  constructor(code: ApiErrorCode, message: string) {
    super(message)
    this.name = 'ApiError'
    this.code = code
  }
}

const TIMEOUT_MS = 15_000

function unreachable() {
  return new ApiError('unreachable', 'Não foi possível falar com o servidor.')
}

export function toApiError(error: unknown): ApiError {
  return error instanceof ApiError ? error : unreachable()
}

async function request<T>(
  path: string,
  method: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE' = 'GET',
  payload?: object,
  signal?: AbortSignal,
): Promise<T> {
  let response: Response
  let body: unknown
  try {
    response = await fetch(path, {
      method,
      signal: signal ? AbortSignal.any([signal, AbortSignal.timeout(TIMEOUT_MS)]) : AbortSignal.timeout(TIMEOUT_MS),
      ...(payload && {
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      }),
    })
    body = await response.json()
  } catch {
    // Rede, timeout ou corpo que não é JSON (ex.: o proxy do Vite com o back desligado).
    throw unreachable()
  }

  if (!response.ok) {
    const detail = (body as { error?: { code?: ApiErrorCode; message?: string } } | null)?.error
    // Todo erro do back tem esse formato; sem ele, a resposta não veio do back.
    if (!detail?.code || !detail.message) throw unreachable()
    throw new ApiError(detail.code, detail.message)
  }
  return body as T
}

function withQuery(path: string, params: object): string {
  const query = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined) query.set(key, String(value))
  }
  const text = query.toString()
  return text ? `${path}?${text}` : path
}

export const getHealth = () => request<Health>('/api/health')

export const getSync = () => request<SyncStatus>('/api/sync')

export const startSync = () => request<SyncStatus>('/api/sync', 'POST')

export const getSummary = (filters: PeriodFilters = {}) =>
  request<Summary>(withQuery('/api/stats/summary', filters))

export const getOpenings = (filters: OpeningFilters = {}) =>
  request<Openings>(withQuery('/api/stats/openings', filters))

export const getAnalysis = () => request<AnalysisStatus>('/api/analysis')

export const startAnalysis = (params: AnalysisParams = {}) =>
  request<AnalysisStatus>(withQuery('/api/analysis', params), 'POST')

export const stopAnalysis = () => request<AnalysisStatus>('/api/analysis/stop', 'POST')

export const getErrorStats = (filters: PeriodFilters = {}) =>
  request<ErrorStats>(withQuery('/api/stats/errors', filters))

export const getGames = (filters: GameFilters = {}) =>
  request<GamesPage>(withQuery('/api/games', filters))

export const getGame = (id: string | number) =>
  request<GameDetail>(`/api/games/${encodeURIComponent(id)}`)

export const analyzeGame = (id: number) =>
  request<GameAnalysisRequest>(`/api/games/${id}/analysis`, 'POST')

export const getWorstMoves = (filters: WorstMovesFilters = {}) =>
  request<WorstMoves>(withQuery('/api/stats/worst-moves', filters))

export const getOpeningIndex = () => request<{ index: IndexStatus }>('/api/openings/index')

export const getRanking = (query: RankingQuery) =>
  request<OpeningRanking>(withQuery('/api/openings/ranking', query))

export const getPosition = (query: PositionQuery) =>
  request<Position>(withQuery('/api/openings/position', query))

export const getPositionEvals = (query: PositionEvalsQuery, signal?: AbortSignal) =>
  request<PositionEvals>(withQuery('/api/openings/position/evals', query), 'GET', undefined, signal)

export const getPositionGames = (query: PositionGamesQuery) =>
  request<PositionGames>(withQuery('/api/openings/position/games', query))

export const getRepertoire = (color: Color) =>
  request<RepertoireList>(withQuery('/api/repertoire', { color }))

export const saveRepertoireMove = (color: Color, line: string[], move: string) =>
  request<RepertoireMark>('/api/repertoire', 'PUT', { color, line, move })

export const removeRepertoireMove = (color: Color, line: string) =>
  request<{ removed: boolean }>(withQuery('/api/repertoire', { color, line }), 'DELETE')

export const getDeviations = (query: DeviationsQuery) =>
  request<Deviations>(withQuery('/api/repertoire/deviations', query))

export const getPuzzles = (query: PuzzleListQuery = {}) =>
  request<PuzzleList>(withQuery('/api/puzzles', query))

export const getPuzzle = (id: string | number, today?: string) =>
  request<PuzzleDetail>(withQuery(`/api/puzzles/${encodeURIComponent(id)}`, { today }))

export const attemptPuzzle = (id: number, body: AttemptBody) =>
  request<PuzzleAttempt>(`/api/puzzles/${id}/attempts`, 'POST', body)

export const getTrainingQueue = (query: { limit?: number; today?: string } = {}) =>
  request<TrainingQueue>(withQuery('/api/training/queue', query))

export const getTrainingMap = (today?: string) =>
  request<TrainingMap>(withQuery('/api/training/map', { today }))

export const getTrainingStats = (query: { days?: number; today?: string } = {}) =>
  request<TrainingStats>(withQuery('/api/training/stats', query))

export const getTipsStatus = () => request<TipsStatus>('/api/tips/status')

export const getTipsSummary = (timeClass?: TimeClass) =>
  request<TipsSummary>(withQuery('/api/tips/summary', { time_class: timeClass }))

export const generateTips = (body: GenerateBody = {}) =>
  request<GenerateResult>('/api/tips/generate', 'POST', body)

export const getTips = (batch?: number) => request<TipsList>(withQuery('/api/tips', { batch }))

export const getTipBatches = (limit?: number) =>
  request<TipsBatches>(withQuery('/api/tips/batches', { limit }))

export const setTipFeedback = (id: number, feedback: TipFeedback | null) =>
  request<Tip>(`/api/tips/${id}`, 'PATCH', { feedback })
