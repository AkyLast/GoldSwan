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
/** As nove classes da etapa 9 (docs/API.md); `classification` continua só com as três de erro. */
export type MoveClassId =
  | 'brilliant'
  | 'great'
  | 'best'
  | 'excellent'
  | 'good'
  | 'inaccuracy'
  | 'missed_opportunity'
  | 'mistake'
  | 'blunder'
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
  /**
   * Etapa 10: as nove classes dos dois lados (os mesmos números de `review.counts` do detalhe). Nulo se a
   * partida não está analisada, é da análise rápida (v1) ou a contagem ainda não foi feita.
   */
  classes?: { user: ClassCountsBySide; opponent: ClassCountsBySide } | null
}

/** Etapa 10: a contagem das classes das partidas é feita em segundo plano, como o índice de posições. */
export interface ClassesIndex {
  state: 'idle' | 'running' | 'failed'
  /** Partidas analisadas na versão 2 que ainda esperam a contagem. */
  pending_games: number
}

export interface GamesPage {
  total: number
  limit: number
  offset: number
  games: GameItem[]
  classes_index?: ClassesIndex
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
  /** Etapa 9: nove classes; null sem análise ou na versão 1 da análise. */
  move_class?: MoveClassId | null
  /** Etapa 9: material entregue que o motor aprova. */
  is_sacrifice?: boolean | null
  /** Etapa 9: quanto o 2º melhor lance perdia para o melhor, em pontos de chance de quem jogou. */
  second_margin?: number | null
  only_move?: boolean | null
}

export type ClassCountsBySide = Partial<Record<MoveClassId, number>>

export interface GameDetail {
  /** `accuracy` só vem no detalhe (a lista não traz). */
  game: GameItem & { accuracy?: { user: number | null; opponent: number | null } | null }
  engine: { version: string; depth: number } | null
  thresholds: ErrorStats['thresholds']
  /** Etapa 9: a ordem das legendas e os cortes de agora (o front não fixa nenhum número). */
  class_rules?: { order: string[] }
  /** Etapa 9: `counts` é null quando `available` é falso (análise rápida ou ausente). */
  review?: {
    available: boolean
    counts: { user: ClassCountsBySide; opponent: ClassCountsBySide } | null
  }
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

// Etapa 4: árvore de aberturas e repertório

export interface IndexStatus {
  state: 'running' | 'idle' | 'failed'
  total_games: number
  pending_games: number
}

/** Toda resposta GET da etapa 4 traz o estado do preenchimento. */
export interface Indexed {
  index: IndexStatus
}

export interface ResultCount {
  games: number
  wins: number
  draws: number
  losses: number
}

export interface OpeningRef {
  eco: string | null
  name: string
  family: string
}

export interface OpeningQuery extends PeriodFilters {
  color: Color
}

/** Etapa 10: o progresso do repertório é por PARTIDA da família; a soma das três contagens é `games`. */
export interface RankedRepertoire {
  /** Posições marcadas que as partidas da família alcançaram (não é "marcas desta linha"). */
  marked_positions: number
  followed: number
  deviated: number
  not_reached: number
}

export interface RankedOpening extends ResultCount {
  family: string
  eco: string | null
  score: number
  line: MoveRef[]
  /** Etapa 10: a posição depois de `line`, para a miniatura. Só no corpo da resposta, nunca em URL. */
  fen: string
  /** Etapa 10: nulo se o usuário não marcou nenhum lance nesta cor. */
  repertoire: RankedRepertoire | null
}

export interface OpeningRanking extends Indexed {
  color: Color
  openings: RankedOpening[]
}

export interface RankingQuery extends OpeningQuery {
  min_games?: number
  limit?: number
}

export interface TreeMove extends MoveRef, ResultCount {
  /** null quando games é 0. */
  score: number | null
  /** Chance de vitória do usuário depois do lance; null sem partida analisada. */
  avg_win_chance: number | null
  analyzed_games: number
  in_theory: boolean
  in_repertoire: boolean
  opening: OpeningRef | null
}

export interface TheoryExit extends MoveRef {
  ply: number
  move_number: number
  by_user: boolean
}

export interface TopExit extends TheoryExit {
  /** Caminho até a posição de onde saiu, sem o lance de saída; vazio na posição inicial. */
  line: MoveRef[]
  games: number
  score: number
  example: { game_id: number; ply: number }
}

export interface Position extends Indexed {
  color: Color
  line: MoveRef[]
  fen: string
  user_to_move: boolean
  in_theory: boolean
  /** null na posição inicial. */
  opening: OpeningRef | null
  stats: ResultCount & { score: number | null; ended_here: number }
  repertoire_move: MoveRef | null
  /** Etapa 10: ausente com `eval=off`. */
  eval?: PositionEval
  moves: TreeMove[]
  theory_exits: { by_user: number; by_opponent: number; none: number; top: TopExit[] }
}

export interface PositionQuery extends OpeningQuery {
  /** UCI separados por vírgula. */
  line?: string
  /** Etapa 10: `off` não toca o motor. */
  eval?: 'on' | 'off'
}

/** Etapa 10: a avaliação do motor na árvore é sempre do ponto de vista da cor do usuário (`pov`). */
export interface EvalRules {
  /** Perda máxima, em pontos, para um lance contar como "melhor do motor". */
  best_loss: number
  /** A partir daqui a tela escreve "perde X pontos". */
  notable_loss: number
}

export type EvalUnavailableReason = 'engine_not_found' | 'engine_failed'

export type EvalTerminal = 'checkmate' | 'stalemate'

export interface EvalJob {
  state: string
  queue_position?: number | null
}

export interface EvalPending {
  status: 'pending'
  pov: Color
  /** Nulo num filho que ainda não foi enfileirado. */
  job?: EvalJob | null
  retry_after_ms: number
  rules?: EvalRules
}

export interface EvalUnavailable {
  status: 'unavailable'
  pov: Color
  reason: EvalUnavailableReason
  message: string
}

interface EvalNumbers {
  pov: Color
  /** Positivo = bom para o usuário; nulo em mate. */
  cp: number | null
  /** Positivo = o usuário dá mate; negativo = leva; 0 só em xeque-mate no tabuleiro. */
  mate: number | null
  win_pct: number
  depth: number
  truncated: boolean
  source: 'cache' | 'engine' | 'rules' | 'parent_lines'
  terminal: EvalTerminal | null
}

export interface BestMove {
  rank: number
  uci: string
  san: string
  cp: number | null
  mate: number | null
  /** A chance do usuário se este lance for jogado. */
  win_pct: number
  /** Perda de quem joga na posição, em pontos de chance, pelo método das linhas. */
  loss: number
  best: boolean
}

export interface PositionEvalReady extends EvalNumbers {
  status: 'ready'
  best_moves: BestMove[]
  rules: EvalRules
}

export type PositionEval = PositionEvalReady | EvalPending | EvalUnavailable

export interface MoveEvalReady extends EvalNumbers {
  status: 'ready'
  /** Pontos perdidos por quem fez o lance (o adversário, se \`by_user\` é falso); nulo enquanto faltar um termo. */
  loss: number | null
  best: boolean | null
}

export type MoveEval = MoveEvalReady | EvalPending | EvalUnavailable

export interface MoveEvalItem {
  uci: string
  san: string
  by_user: boolean
  eval: MoveEval
}

export interface PositionEvalsQuery {
  color: Color
  /** UCI separados por vírgula; nunca uma FEN. */
  line?: string
  /** Até 12 lances desta posição, na ordem da tela. */
  moves?: string
  wait_ms?: number
}

export interface PositionEvals {
  color: Color
  line: MoveRef[]
  position: PositionEval
  moves: MoveEvalItem[]
  /** Nenhum item está pendente: pode parar de repetir. */
  complete: boolean
  /** Só quando `complete` é falso. */
  retry_after_ms?: number
}

export interface PositionGamesQuery extends PositionQuery {
  move?: string
  limit?: number
  offset?: number
}

export interface PositionGame {
  id: number
  end_time: string
  opponent: string
  opponent_rating: number | null
  result: Result
  time_class: TimeClass
  opening_name: string
  /** Do lance jogado a partir da posição; se move é null, um depois do último. */
  ply: number
  move: MoveRef | null
  theory_exit: TheoryExit | null
}

export interface PositionGames extends Indexed {
  total: number
  limit: number
  offset: number
  games: PositionGame[]
}

export interface RepertoireMark {
  color: Color
  line: MoveRef[]
  fen: string
  move: MoveRef
  updated_at: string
}

export interface RepertoireEntry {
  line: MoveRef[]
  fen: string
  move: MoveRef
  opening: OpeningRef | null
  /** Partidas, nesta posição, em que o lance foi ou não o marcado. */
  followed: number
  deviated: number
  updated_at: string
}

export interface RepertoireList extends Indexed {
  color: Color
  entries: RepertoireEntry[]
}

export interface Deviation {
  game: { id: number; end_time: string; opponent: string; result: Result; time_class: TimeClass }
  ply: number
  move_number: number
  line: MoveRef[]
  played: MoveRef
  expected: MoveRef
}

export interface Deviations extends Indexed {
  color: Color
  marked_positions: number
  games_reached: number
  total: number
  limit: number
  offset: number
  deviations: Deviation[]
}

export interface DeviationsQuery extends OpeningQuery {
  limit?: number
  offset?: number
}

// Etapa 5: puzzles e treino (docs/API.md, "Etapa 5")

export type PuzzleTheme = 'mate' | 'fork' | 'skewer' | 'pin' | 'hanging' | 'other'
export type PuzzleState = 'new' | 'learning' | 'reviewing' | 'mastered'

/** Preenchimento dos puzzles; vem em toda resposta GET da etapa. */
export interface Generation {
  /** `running`: gerando (consultar de novo); `idle` com `pending > 0`: a thread ainda vai ligar. */
  state: 'running' | 'idle' | 'failed'
  /** Partidas com análise concluída. 0 = o usuário ainda não analisou nada. */
  total: number
  pending: number
  error: 'engine_not_found' | 'engine_crashed' | 'games_skipped' | 'internal_error' | null
  /** Partidas puladas nesta execução (só > 0 com error 'games_skipped'); continuam em `pending`. */
  skipped: number
}

export interface PuzzleProgress {
  state: Exclude<PuzzleState, 'new'>
  box: number
  /** AAAA-MM-DD */
  due_on: string
  attempts: number
  hits: number
  last_on: string
}

/** Item de lista ou fila: nunca traz a solução. Puzzles sem partida (outros `kind`) têm campos nulos. */
export interface PuzzleItem {
  id: number
  kind: string
  game_id: number | null
  ply: number | null
  move_number: number | null
  fen: string
  epd: string
  /** Quem joga (o usuário): orienta o tabuleiro. */
  color: Color
  last_move: MoveRef | null
  phase: Phase
  theme: PuzzleTheme
  loss: number | null
  classification: Classification | null
  opening: {
    eco: string | null
    name: string
    family: string
    in_theory: boolean
    line: string
  } | null
  /** Ainda não liberado na trilha; não impede tentar. */
  locked: boolean
  progress: PuzzleProgress | null
}

export interface Thresholds {
  inaccuracy: number
  mistake: number
  blunder: number
}

interface WithGeneration {
  generation: Generation
  /** Data local enviada (ou a UTC do servidor). */
  today: string
}

export interface PuzzleList extends WithGeneration {
  thresholds: Thresholds
  total: number
  items: PuzzleItem[]
}

export interface PuzzleListQuery {
  phase?: Phase
  theme?: PuzzleTheme
  state?: PuzzleState
  due?: boolean
  locked?: boolean
  game_id?: number
  kind?: string
  family?: string
  epd?: string
  sort?: 'loss' | 'recent' | 'due'
  limit?: number
  offset?: number
  today?: string
}

export interface PuzzleDetail extends WithGeneration {
  thresholds: Thresholds
  puzzle: PuzzleItem
  game: {
    id: number
    url: string
    end_time: string
    opponent: string
    result: Result
    time_class: TimeClass
  } | null
  engine: { version: string; depth: number } | null
}

export interface AttemptBody {
  /** UCI; ou `give_up`, nunca os dois. */
  move?: string
  give_up?: boolean
  today?: string
}

export interface PuzzleAttempt {
  puzzle_id: number
  correct: boolean
  gave_up: boolean
  /** Primeira tentativa do dia: a única que mexe na caixa. */
  counted: boolean
  move: MoveRef | null
  /** Só em acerto ou desistência; no erro vêm nulos, para tentar de novo. */
  solution: MoveRef | null
  line: MoveRef[] | null
  mistake: MoveRef | null
  progress: PuzzleProgress
  today: string
}

export interface TrainingQueue extends WithGeneration {
  counts: { due: number; new_available: number; new_today: number; new_per_day: number }
  items: PuzzleItem[]
}

export interface Trail {
  phase: Phase
  theme: PuzzleTheme
  errors: number
  avg_loss: number
  total: number
  unlocked: number
  solved: number
  states: Record<PuzzleState, number>
  due: number
}

export interface TrainingMap extends WithGeneration {
  totals: { puzzles: number; new: number; learning: number; reviewing: number; mastered: number; due: number }
  coverage: { errors: number; puzzles: number; discarded: number }
  unlock: { initial: number; step: number; per_solved: number; new_per_day: number }
  trails: Trail[]
}

export interface TrainingStats extends WithGeneration {
  reviewed: number
  correct: number
  accuracy: number | null
  streak_days: number
  by_day: { date: string; reviewed: number; correct: number }[]
  by_theme: { theme: PuzzleTheme; reviewed: number; correct: number; accuracy: number | null }[]
}


// ---- Etapa 6: dicas com LLM (docs/API.md, "Etapa 6")

export type LlmProvider = 'none' | 'openai_compat' | 'anthropic'
export type LlmProblem =
  | 'disabled'
  | 'missing_model'
  | 'missing_base_url'
  | 'invalid_base_url'
  | 'missing_api_key'
  | 'insecure_base_url'
export type TipsErrorCode =
  | 'provider_unreachable'
  | 'provider_timeout'
  | 'provider_auth'
  | 'provider_error'
  | 'provider_truncated'
  | 'provider_refused'
  | 'invalid_response'
  | 'no_valid_tips'
  | 'internal_error'
export type DiscardReason =
  | 'malformed'
  | 'unknown_source'
  | 'unknown_action'
  | 'number_not_in_summary'
  | 'move_not_in_summary'
  | 'over_limit'
export type TipPriority = 'high' | 'medium' | 'low'
export type TipFeedback = 'useful' | 'dismissed'

export interface TipsGeneration {
  state: 'idle' | 'running' | 'failed'
  step: 'waiting_provider' | 'retrying' | 'saving' | null
  started_at: string | null
  finished_at: string | null
  error: TipsErrorCode | null
  message: string | null
  /** Em `failed`: false = nada saiu da máquina; true = o resumo pode ter chegado ao provedor; null = sem erro. */
  data_may_have_been_sent: boolean | null
  result: {
    /** `no_tips`: o modelo respondeu sem dicas (não é falha e não grava lote). */
    outcome: 'saved' | 'no_tips'
    batch: number | null
    tips: number
    discarded: { reason: DiscardReason; title: string }[]
    /** Em `no_valid_tips`: quantos descartes por motivo (campo aditivo; pode faltar). */
    discard_reasons?: Partial<Record<DiscardReason, number>> | DiscardReason[]
    retried: boolean
  } | null
}

export interface TipsDestination {
  host: string
  local: boolean
  /** A chamada passaria por um proxy do ambiente do servidor (a URL dele nunca sai do back). */
  via_proxy: boolean
}

export interface TipsStatus {
  configured: boolean
  problem: LlmProblem | null
  provider: LlmProvider
  model: string | null
  /** Só diz se há chave; ela nunca vem do servidor. */
  api_key_set: boolean
  problem_message: string | null
  destination: TipsDestination | null
  limits: { max_tips: number; key_positions: number; timeout_seconds: number }
  prompt_version: number
  generation: TipsGeneration
}

export interface TipsSummary {
  hash: string
  estimated_tokens: number
  empty: boolean
  reason: 'no_analyzed_games' | null
  /** Blocos do resumo (ver o contrato); a tela só lê `scope` e conta os itens de cada lista. */
  summary: {
    scope?: {
      games?: number
      analyzed_games?: number
      games_without_analysis?: number
      small_sample?: boolean
      trimmed?: boolean
      first_game?: string | null
      last_game?: string | null
    }
    [block: string]: unknown
  }
  prompt: { version: number; system: string; user_prefix: string; max_tips: number }
  destination: (TipsDestination & { provider: LlmProvider; model: string }) | null
}

export type TipAction =
  | { type: 'open_trail'; label: string; target: { phase: Phase | null; theme: PuzzleTheme | null } }
  | { type: 'open_opening'; label: string; target: { color: Color; line: MoveRef[] } }
  | { type: 'open_position'; label: string; target: { game_id: number; ply: number } }

export interface TipSource {
  key: string
  /** Retrato do item do resumo no momento da geração. */
  stat: Record<string, unknown> & { id?: string }
}

export interface Tip {
  id: number
  position: number
  title: string
  explanation: string
  priority: TipPriority
  feedback: TipFeedback | null
  sources: TipSource[]
  action: TipAction | null
}

export interface TipBatch {
  id: number
  created_at: string
  provider: string
  model: string
  prompt_version: number
  summary_hash: string
  time_class: TimeClass | null
  outdated: boolean
}

export interface TipsList {
  batch: TipBatch | null
  tips: Tip[]
  generation: TipsGeneration
}

export interface TipBatchItem extends Omit<TipBatch, 'outdated'> {
  tips: number
  useful: number
  dismissed: number
}

export interface TipsBatches {
  batches: TipBatchItem[]
}

export interface GenerateBody {
  confirm_send?: boolean
  summary_hash?: string
  time_class?: TimeClass
  force?: boolean
}

export interface GenerateResult {
  reused: boolean
  batch: number | null
  generation: TipsGeneration
}
