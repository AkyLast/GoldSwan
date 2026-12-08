import type {
  AnalysisParams,
  AnalysisStatus,
  ErrorStats,
  GameAnalysisRequest,
  GameDetail,
  GameFilters,
  GamesPage,
  Health,
  OpeningFilters,
  Openings,
  PeriodFilters,
  Summary,
  SyncStatus,
  WorstMoves,
  WorstMovesFilters,
} from './types'

export type ApiErrorCode =
  | 'not_found'
  | 'game_not_found'
  | 'method_not_allowed'
  | 'user_not_configured'
  | 'sync_in_progress'
  | 'analysis_in_progress'
  | 'engine_not_found'
  | 'invalid_parameter'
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

async function request<T>(path: string, method: 'GET' | 'POST' = 'GET'): Promise<T> {
  let response: Response
  let body: unknown
  try {
    response = await fetch(path, { method, signal: AbortSignal.timeout(TIMEOUT_MS) })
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
