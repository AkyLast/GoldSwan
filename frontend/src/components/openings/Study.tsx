import { Fragment, useEffect, useMemo, useRef, useState, type FormEvent } from 'react'
import { Link, useSearchParams } from 'react-router'
import {
  getPosition,
  removeRepertoireMove,
  saveRepertoireMove,
  toApiError,
} from '../../api/client'
import type { Color, MoveRef, PeriodFilters, Position } from '../../api/types'
import { uciSquares } from '../../chess'
import { formatCount } from '../../format'
import { useLiveResource } from '../../hooks/useLiveResource'
import { useShowArrows } from '../../hooks/useShowArrows'
import { useTreeEval } from '../../hooks/useTreeEval'
import { useVisibleRows } from '../../hooks/useVisibleRows'
import {
  MAX_LINE,
  legalMoves,
  openingsLink,
  plyNotation,
  type ParsedLine,
} from '../../openingParams'
import { engineMoveList, mostPlayed, treeArrowLegend, treeArrows } from '../../treeArrows'
import { Board } from '../Board'
import { Card } from '../Card'
import { EvalBar } from '../EvalBar'
import { Loading } from '../Loading'
import { EngineCard } from './EngineCard'
import { PositionGames } from './PositionGames'
import { TheoryExits } from './TheoryExits'
import { TreeMoves, type TreeEngine } from './TreeMoves'
import {
  RequestError,
  TheoryBadge,
  recordText,
  useObserveIndex,
  type IndexProps,
} from './shared'

interface StudyProps extends IndexProps {
  color: Color
  filters: PeriodFilters
  position: ParsedLine
  /** Filtro de lance seguinte da lista de partidas. */
  move: string
  page: number
}

export function Study({ color, filters, position, move, page, version, observe }: StudyProps) {
  const [, setParams] = useSearchParams()
  const ucis = position.moves.map((m) => m.uci)
  const line = ucis.join(',')
  const positionKey = `${color}|${line}`

  // A avaliação do motor só é pedida aqui, na tela da árvore (eval=on); nenhuma outra tela chama /position.
  const query = { color, ...filters, ...(line && { line }), eval: 'on' as const }
  const resource = useLiveResource(true, JSON.stringify(query), version, () => getPosition(query))
  useObserveIndex(resource.data, observe)
  const data = resource.data

  // Na ordem da tela: os jogados e, abaixo, a teoria que ainda não foi jogada.
  const rowOrder = useMemo(
    () => [...(data?.moves.filter((m) => m.games > 0) ?? []), ...(data?.moves.filter((m) => m.games === 0) ?? [])].map((m) => m.uci),
    [data?.moves],
  )
  const rows = useVisibleRows(rowOrder)
  const engine = useTreeEval({ color, line, initial: data?.eval, visible: data ? rows.visible : [] })
  const engineView = engine.position
  const engineOff = engineView?.status === 'unavailable'
  // Sem motor (o back disse) ou sem o campo `eval`: nada a mostrar, só o aviso do cartão. A moldura da barra
  // fica enquanto a posição carrega e some quando se sabe que não há avaliação (sem reservar espaço à toa).
  const hideBar = engineOff || (data !== null && data !== undefined && !data.eval)
  // Falha da própria posição (ex.: 422 por um parâmetro inválido) não pode deixar a barra "calculando".
  const barStatus =
    engineView?.status === 'ready'
      ? 'ready'
      : engine.phase === 'gave-up' || engine.phase === 'error' || (resource.error && !data)
        ? 'unavailable'
        : 'pending'
  const treeEngine: TreeEngine = {
    enabled: Boolean(data) && !engineOff && data?.eval !== undefined,
    items: engine.items,
    rules: engine.rules,
    requested: rows.visible,
    stalled: engine.phase === 'gave-up' || engine.phase === 'error',
    rowRef: rows.rowRef,
  }

  const [showArrows, setShowArrows] = useShowArrows()
  const [focused, setFocused] = useState<{ key: string; uci: string } | null>(null)
  const focusMove = (uci: string | null) => setFocused(uci === null ? null : { key: positionKey, uci })
  const arrowSet = treeArrows(
    engineMoveList(engineView),
    mostPlayed(data?.moves),
    focused?.key === positionKey ? focused.uci : null,
    data?.user_to_move ?? true,
  )
  const arrowLegend = showArrows ? treeArrowLegend(arrowSet, data?.user_to_move ?? true) : []

  const legal = legalMoves(position.fen)
  const canAdvance = ucis.length < MAX_LINE
  // Par: vez das brancas. O repertório só vale na vez do usuário.
  const userTurn = (ucis.length % 2 === 0) === (color === 'white')
  const canMark = userTurn && ucis.length < MAX_LINE
  const ply = ucis.length + 1

  function goTo(target: string[]) {
    setParams(new URLSearchParams(openingsLink({ color, filters, line: target }).split('?')[1]))
  }
  const advance = (uci: string) => canAdvance && goTo([...ucis, uci])

  function setGamesParam(name: 'move' | 'page', value: string, replace = false) {
    setParams(
      (current) => {
        const next = new URLSearchParams(current)
        if (value) next.set(name, value)
        else next.delete(name)
        if (name === 'move') next.delete('page')
        return next
      },
      { replace },
    )
  }

  // Ao mudar de posição, o foco vai para o título dela (o botão clicado deixa de existir).
  const title = useRef<HTMLHeadingElement>(null)
  const previousLine = useRef(line)
  useEffect(() => {
    if (previousLine.current === line) return
    previousLine.current = line
    title.current?.focus()
  }, [line])

  const repertoire = useRepertoire(positionKey, resource.reload)
  const mark = (uci: string) => repertoire.save(color, ucis, uci)
  const unmark = () => repertoire.remove(color, line)

  const lastMove = ucis.at(-1)
  const name = ucis.length === 0 ? 'Posição inicial' : (data?.opening?.name ?? 'Posição')
  const boardLabel =
    ucis.length === 0
      ? 'Posição inicial'
      : `Posição depois de ${plyNotation(ucis.length, position.moves.at(-1)!.san)}`
  const gamesMove = legal.find((candidate) => candidate.uci === move)

  return (
    <>
      <div className="game-layout">
        <div className="card game-board">
          <h2 ref={title} tabIndex={-1} className="position-title">
            {name}
          </h2>
          {data && (
            <p className="position-tags">
              {data.opening?.eco && <span className="muted">ECO {data.opening.eco}</span>}
              <TheoryBadge inTheory={data.in_theory} />
            </p>
          )}
          <LinePath color={color} filters={filters} moves={position.moves} />
          <div className="board-with-eval board-with-eval-top">
            {!hideBar && (
              <EvalBar
                layout="horizontal"
                orientation={color}
                pov={color}
                precise
                status={barStatus}
                cp={engineView?.status === 'ready' ? engineView.cp : undefined}
                mate={engineView?.status === 'ready' ? engineView.mate : undefined}
                winPct={engineView?.status === 'ready' ? engineView.win_pct : undefined}
                terminal={engineView?.status === 'ready' ? engineView.terminal : null}
              />
            )}
            <div className="board-slot">
              <Board
                fen={position.fen}
                orientation={color}
                label={boardLabel}
                highlights={
                  lastMove
                    ? Object.values(uciSquares(lastMove)).map((square) => ({ square, tone: 'move' }))
                    : []
                }
                arrows={showArrows ? arrowSet.arrows : undefined}
                onMove={canAdvance ? advance : undefined}
              />
            </div>
          </div>
          <label className="choice">
            <input type="checkbox" checked={showArrows} onChange={(event) => setShowArrows(event.target.checked)} />
            <span>Mostrar setas</span>
          </label>
          {arrowLegend.length > 0 && (
            <p className="support board-legend">
              {arrowLegend.map((group, index) => (
                <Fragment key={group.role}>
                  {index > 0 && ' · '}
                  <span className={`arrow-swatch arrow-swatch-${group.role}`} aria-hidden="true" />
                  {group.text}
                </Fragment>
              ))}
            </p>
          )}
          <div className="board-actions">
            <button
              type="button"
              className="button button-secondary"
              onClick={() => goTo(ucis.slice(0, -1))}
              disabled={ucis.length === 0}
            >
              Voltar um lance
            </button>
            <button
              type="button"
              className="button button-secondary"
              onClick={() => goTo([])}
              disabled={ucis.length === 0}
            >
              Ir para o início
            </button>
          </div>
          {canAdvance && legal.length > 0 ? (
            <>
              <p className="support">Jogue no tabuleiro ou escolha um lance na lista.</p>
              <OtherMove
                key={positionKey}
                legal={legal}
                onView={advance}
                onMark={canMark && data ? mark : undefined}
                saving={repertoire.saving}
              />
            </>
          ) : (
            !canAdvance && <p className="support">A árvore vai até o 20º lance de cada lado.</p>
          )}
        </div>

        <div className="game-side">
          {resource.error ? (
            <RequestError
              title="Não foi possível carregar a posição"
              error={resource.error}
              onRetry={resource.reload}
            />
          ) : !data ? (
            <Loading label="Carregando a posição…" variant="review" />
          ) : (
            <>
              <Card title="Nesta posição">
                <p>{recordText(data.stats)}.</p>
                {data.stats.ended_here > 0 && (
                  <p className="support">
                    {formatCount(data.stats.ended_here, 'partida terminou', 'partidas terminaram')}{' '}
                    aqui.
                  </p>
                )}
                <p className="muted">
                  {data.user_to_move
                    ? 'Sua vez: os lances abaixo são seus.'
                    : 'Vez do adversário: os lances abaixo são dele, e os resultados continuam sendo os seus.'}
                </p>
              </Card>

              {data.eval !== undefined && (
                <EngineCard
                  position={engineView}
                  phase={engine.phase}
                  ply={ply}
                  userToMove={data.user_to_move}
                  onRetry={engine.retry}
                  onPlay={canAdvance ? advance : undefined}
                  onFocusMove={focusMove}
                />
              )}

              {canMark && data.user_to_move && (
                <Repertoire
                  mark={data.repertoire_move}
                  ply={ply}
                  saving={repertoire.saving}
                  message={repertoire.message}
                  error={repertoire.error}
                  onRemove={unmark}
                />
              )}
            </>
          )}
        </div>
      </div>

      {data && (
        <TreeMoves
          position={data}
          ply={ply}
          filtered={Object.keys(filters).length > 0}
          saving={repertoire.saving}
          engine={treeEngine}
          onFocusMove={focusMove}
          onPlay={canAdvance ? advance : undefined}
          onMark={canMark && data.user_to_move ? mark : undefined}
          onShowGames={(uci) => {
            setGamesParam('move', uci)
            document.getElementById('partidas-da-posicao')?.scrollIntoView?.()
          }}
        />
      )}

      {data && <TheoryExits exits={data.theory_exits} games={data.stats.games} />}

      <PositionGames
        color={color}
        filters={filters}
        line={line}
        ply={ply}
        move={gamesMove}
        options={gameOptions(data, gamesMove)}
        page={page}
        version={version}
        observe={observe}
        onMove={(uci) => setGamesParam('move', uci)}
        onPage={(target, replace) => setGamesParam('page', target > 1 ? String(target) : '', replace)}
      />
    </>
  )
}

/** Lances jogados a partir daqui, mais o que está no filtro. */
function gameOptions(data: Position | null, selected: MoveRef | undefined): MoveRef[] {
  const played: MoveRef[] = data?.moves.filter((m) => m.games > 0) ?? []
  if (selected && !played.some((m) => m.uci === selected.uci)) return [...played, selected]
  return played
}

function LinePath({
  color,
  filters,
  moves,
}: {
  color: Color
  filters: PeriodFilters
  moves: MoveRef[]
}) {
  const ucis = moves.map((m) => m.uci)
  return (
    <nav aria-label="Caminho de lances">
      <ol className="line-path">
        {[{ uci: '', san: 'Início' }, ...moves].map((move, index) => (
          <li key={index}>
            <Link
              className="line-step"
              to={openingsLink({ color, filters, line: ucis.slice(0, index) })}
              aria-current={index === moves.length ? 'step' : undefined}
            >
              {index === 0
                ? move.san
                : index % 2 === 1
                  ? `${Math.ceil(index / 2)}. ${move.san}`
                  : move.san}
            </Link>
          </li>
        ))}
      </ol>
    </nav>
  )
}

/** Para quem não usa o mouse, ou quer um lance que não está na lista. */
function OtherMove({
  legal,
  onView,
  onMark,
  saving,
}: {
  legal: MoveRef[]
  onView: (uci: string) => void
  onMark?: (uci: string) => void
  saving: boolean
}) {
  const [uci, setUci] = useState('')

  function submit(event: FormEvent) {
    event.preventDefault()
    if (uci) onView(uci)
  }

  return (
    <form className="other-move" onSubmit={submit}>
      <label className="field">
        Outro lance
        <select value={uci} onChange={(e) => setUci(e.target.value)}>
          <option value="">Escolha…</option>
          {legal.map((move) => (
            <option key={move.uci} value={move.uci}>
              {move.san}
            </option>
          ))}
        </select>
      </label>
      <button type="submit" className="button button-secondary" disabled={!uci}>
        Ver posição
      </button>
      {onMark && (
        <button
          type="button"
          className="button button-secondary"
          onClick={() => onMark(uci)}
          disabled={!uci || saving}
        >
          Marcar no repertório
        </button>
      )}
    </form>
  )
}

/** Gravação da marca. Mensagens valem só para a posição em que o pedido foi feito. */
function useRepertoire(positionKey: string, onChanged: () => void) {
  const [state, setState] = useState<{
    key: string
    saving: boolean
    message: string | null
    error: string | null
  }>({ key: '', saving: false, message: null, error: null })

  async function run(request: () => Promise<string>) {
    const key = positionKey
    setState({ key, saving: true, message: null, error: null })
    // Um pedido antigo não apaga o andamento de outro feito depois, em outra posição.
    const finish = (message: string | null, error: string | null) =>
      setState((now) => (now.key === key ? { key, saving: false, message, error } : now))
    try {
      finish(await request(), null)
      onChanged()
    } catch (caught) {
      finish(null, toApiError(caught).message)
    }
  }

  const current = state.key === positionKey
  return {
    saving: current && state.saving,
    message: current ? state.message : null,
    error: current ? state.error : null,
    save: (color: Color, line: string[], uci: string) =>
      run(async () => {
        const saved = await saveRepertoireMove(color, line, uci)
        return `Lance salvo no repertório: ${saved.move.san}.`
      }),
    remove: (color: Color, line: string) =>
      run(async () => {
        await removeRepertoireMove(color, line)
        return 'Marca removida.'
      }),
  }
}

function Repertoire({
  mark,
  ply,
  saving,
  message,
  error,
  onRemove,
}: {
  mark: MoveRef | null
  ply: number
  saving: boolean
  message: string | null
  error: string | null
  onRemove: () => void
}) {
  return (
    <Card title="Seu repertório">
      {mark ? (
        <>
          <p>
            Lance marcado aqui: <strong>{plyNotation(ply, mark.san)}</strong>
          </p>
          <div>
            <button
              type="button"
              className="button button-secondary"
              onClick={onRemove}
              disabled={saving}
            >
              Remover do repertório
            </button>
          </div>
        </>
      ) : (
        <p className="muted">Nenhum lance marcado nesta posição.</p>
      )}
      <p className="support">
        A marca vale para a posição (qualquer ordem de lances) e para todo o histórico, sem depender
        dos filtros.
      </p>
      <p role="status">{saving ? 'Salvando…' : message}</p>
      {error && (
        <p className="text-danger" role="alert">
          {error}
        </p>
      )}
    </Card>
  )
}
