import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Link, useSearchParams } from 'react-router'
import { getGames, getOpenings } from '../api/client'
import type { GameAnalysisStatus, GameFilters, GameItem, GamesPage } from '../api/types'
import {
  CLASSIFICATIONS,
  COLOR_NAME,
  RESULT_LABEL,
  TIME_CLASS_LABEL,
  errorCounts,
} from '../chess'
import { TIME_CLASSES } from '../components/Filters'
import { ListAccuracy } from '../components/GameAccuracy'
import { HealthNotices } from '../components/HealthNotices'
import { InvalidPeriod } from '../components/InvalidPeriod'
import { useLayoutContext } from '../components/Layout'
import { Notice } from '../components/Notice'
import { Loading } from '../components/Loading'
import { IndexNotice } from '../components/openings/IndexNotice'
import { PageHeader } from '../components/PageHeader'
import { formatCount, formatDateTime, formatNumber } from '../format'
import { ClassGlyph } from '../components/ClassGlyph'
import { classChips, classesNotice, classesSpoken, gameClasses } from '../gameClasses'
import { isPeriodInverted, readGameFilters } from '../gameFilters'
import { useIndexStatus } from '../hooks/useIndexStatus'
import { useResource } from '../hooks/useResource'

export const PAGE_SIZE = 20

const CLASSES_POLL_MS = 5000

const STATUS_LABEL: Record<Exclude<GameAnalysisStatus, 'done'>, string> = {
  pending: 'Não analisada',
  queued: 'Na fila de análise',
  analyzing: 'Analisando',
  failed: 'Análise falhou',
}

export function Partidas() {
  const { health } = useLayoutContext()
  const enabled = health.kind === 'ok' && Boolean(health.username)
  // A URL é a fonte dos filtros e da página: dá para recarregar, voltar e compartilhar.
  const [params, setParams] = useSearchParams()
  const filters = readGameFilters(params)
  const askedPage = Number(params.get('page'))
  const page = Number.isInteger(askedPage) && askedPage > 1 ? askedPage : 1

  const query: GameFilters = { ...filters, limit: PAGE_SIZE, offset: (page - 1) * PAGE_SIZE }
  const inverted = isPeriodInverted(filters)
  // O nome das aberturas só fica completo depois do preenchimento do índice: recarrega ao fim.
  const { index, version } = useIndexStatus(enabled)
  const games = useResource(
    enabled && !inverted,
    JSON.stringify([query, version]),
    () => getGames(query),
    // O refresh da contagem das classes roda de fundo: se falhar, a lista que está na tela fica.
    { keepOnReloadError: true },
  )

  // Contando as classes em segundo plano: pergunta de novo em alguns segundos, só enquanto durar.
  const counting = games.data?.classes_index?.state === 'running'
  const { reload, settled } = games
  // Rearma a cada consulta terminada, inclusive a que falhou (os dados não mudam e o efeito não rodaria).
  useEffect(() => {
    if (!counting) return
    const timer = setTimeout(reload, CLASSES_POLL_MS)
    return () => clearTimeout(timer)
  }, [counting, reload, settled])
  const announcement = useClassesAnnouncement(games.data?.classes_index?.state)

  /** Muda um filtro e volta para a primeira página. */
  function setFilter(name: string, value: string) {
    // Digitar uma data muda o valor várias vezes: não empilhar uma entrada por tecla.
    const replace = name === 'from' || name === 'to'
    setParams((current) => {
      const next = new URLSearchParams(current)
      if (value) next.set(name, value)
      else next.delete(name)
      // O grupo só vale para o nome de abertura que veio junto.
      if (name === 'opening') next.delete('opening_group')
      next.delete('page')
      return next
    }, { replace })
  }

  function goToPage(target: number, replace = false) {
    setParams(
      (current) => {
        const next = new URLSearchParams(current)
        if (target > 1) next.set('page', String(target))
        else next.delete('page')
        return next
      },
      { replace },
    )
  }

  const filtered = Object.keys(filters).length > 0
  const data = games.data
  const pages = data ? Math.max(1, Math.ceil(data.total / PAGE_SIZE)) : 1
  const search = params.toString()

  // Página além da última (endereço antigo ou digitado): leva para a última, sem empilhar histórico.
  const outOfRange = data !== null && data.total > 0 && page > pages
  useEffect(() => {
    if (outOfRange) goToPage(pages, true)
  }, [outOfRange, pages])

  return (
    <>
      <title>Partidas · Treinador</title>
      <PageHeader title="Partidas" subtitle="Da mais recente para a mais antiga." />
      <HealthNotices loading="list" />

      {enabled && (
        <>
          <IndexNotice index={index} />
          <GameFilterBar filters={filters} onChange={setFilter} version={version} />
          {filtered && (
            <div>
              <button type="button" className="button button-secondary" onClick={() => setParams({})}>
                Limpar filtros
              </button>
            </div>
          )}

          {inverted ? (
            <InvalidPeriod />
          ) : games.error ? (
            <Notice title="Não foi possível carregar as partidas" tone="danger">
              <p>{games.error.message}</p>
              <button type="button" className="button button-secondary" onClick={games.reload}>
                Tentar de novo
              </button>
            </Notice>
          ) : !data || outOfRange ? (
            <Loading label="Carregando partidas…" variant="list" />
          ) : data.total === 0 ? (
            <Notice title={filtered ? 'Nenhuma partida com esses filtros' : 'Nenhuma partida ainda'}>
              {!filtered && (
                <p>
                  Sincronize as partidas no <Link to="/">Painel</Link>.
                </p>
              )}
            </Notice>
          ) : (
            <div className="results" aria-busy={games.loading}>
              <p className="muted" role="status">
                {formatCount(data.total, 'partida', 'partidas')}
                {data.total > PAGE_SIZE && ` · página ${page} de ${pages}`}
              </p>
              <ClassesIndexNote index={data.classes_index} announcement={announcement} />
              {games.refreshError && (
                <p className="support classes-note">
                  Não foi possível atualizar a contagem agora. Tentando de novo em alguns segundos.
                </p>
              )}
              {data.games.length === 0 ? (
                <Notice title="Esta página não tem partidas">
                  <button type="button" className="button button-secondary" onClick={() => goToPage(1)}>
                    Ir para a primeira página
                  </button>
                </Notice>
              ) : (
                <ul className="game-list" aria-label="Partidas">
                  {data.games.map((game) => (
                    <GameRow key={game.id} game={game} listSearch={search} />
                  ))}
                </ul>
              )}
              {pages > 1 && (
                <nav className="pagination" aria-label="Páginas">
                  <button
                    type="button"
                    className="button button-secondary"
                    onClick={() => goToPage(Math.min(page - 1, pages))}
                    disabled={page <= 1}
                  >
                    Anterior
                  </button>
                  <button
                    type="button"
                    className="button button-secondary"
                    onClick={() => goToPage(page + 1)}
                    disabled={page >= pages}
                  >
                    Próxima
                  </button>
                </nav>
              )}
            </div>
          )}
        </>
      )}
    </>
  )
}

/** O que o leitor de tela ouve da contagem: só a mudança de estado, nunca o número que muda a cada consulta. */
function useClassesAnnouncement(state: 'idle' | 'running' | 'failed' | undefined) {
  const [announcement, setAnnouncement] = useState('')
  const previous = useRef(state)
  useEffect(() => {
    if (state === 'running') setAnnouncement('Contando as classes dos lances e a precisão.')
    else if (previous.current === 'running' && state === 'idle') setAnnouncement('A contagem das classes e da precisão terminou.')
    else if (state === 'failed') setAnnouncement('')
    previous.current = state
  }, [state])
  return announcement
}

function ClassesIndexNote({ index, announcement }: { index: GamesPage['classes_index']; announcement: string }) {
  const notice = classesNotice(index)
  return (
    <>
      <span className="visually-hidden" role="status">
        {announcement}
      </span>
      {notice && (
        <p className="support classes-note" role={notice.kind === 'failed' ? 'alert' : undefined}>
          {notice.text}
        </p>
      )}
    </>
  )
}

function GameRow({ game, listSearch }: { game: GameItem; listSearch: string }) {
  const { errors } = game
  const classes = gameClasses(game)
  return (
    <li>
      <Link className="game-row" to={`/partidas/${game.id}`} state={{ listSearch }}>
        <span className={`result result-${game.result}`}>{RESULT_LABEL[game.result]}</span>
        <span className="game-main">
          <span className="game-opponent">
            {game.opponent}
            {game.opponent_rating !== null && ` (${game.opponent_rating})`}
          </span>
          <span className="support">
            {formatDateTime(game.end_time)} · de {COLOR_NAME[game.color]} ·{' '}
            {TIME_CLASS_LABEL[game.time_class]}
          </span>
          <span className="support">{game.opening_name}</span>
        </span>
        <span className="game-score">
          <ListAccuracy game={game} />
          <span
            className="game-analysis"
            title={
              classes
                ? 'Seus lances por classe, como na revisão da partida'
                : game.analysis_status === 'done' && errors
                  ? 'Contagem simplificada de imprecisões, erros e capivaradas, até a contagem das classes ficar pronta'
                  : undefined
            }
          >
            {classes ? (
              <>
                <span className="visually-hidden">Seus lances: {classesSpoken(classes)}</span>
                {classChips(classes).map(({ id, label, count }) => (
                  <span key={id} className="mark-count" aria-hidden="true" title={label}>
                    <ClassGlyph classification={id} />
                    {formatNumber(count)}
                  </span>
                ))}
              </>
            ) : game.analysis_status === 'done' && errors ? (
              <>
                {/* Para leitor de tela, as contagens em palavras; na tela, símbolo e número. */}
                <span className="visually-hidden">
                  Erros, contagem simplificada: {Object.values(errorCounts(errors)).join(', ')}
                </span>
                {(
                  [
                    ['inaccuracy', errors.inaccuracies],
                    ['mistake', errors.mistakes],
                    ['blunder', errors.blunders],
                  ] as const
                ).map(([classification, count]) => (
                  <span
                    key={classification}
                    className="mark-count"
                    aria-hidden="true"
                    title={`${CLASSIFICATIONS[classification].label} (contagem simplificada)`}
                  >
                    <ClassGlyph classification={classification} />
                    {formatNumber(count)}
                  </span>
                ))}
              </>
            ) : (
              <span className="badge badge-neutral">
                {game.analysis_status === 'done' ? 'Analisada' : STATUS_LABEL[game.analysis_status]}
              </span>
            )}
          </span>
        </span>
      </Link>
    </li>
  )
}

function GameFilterBar({
  filters,
  onChange,
  version,
}: {
  filters: GameFilters
  onChange: (name: string, value: string) => void
  version: number
}) {
  const group = filters.opening_group ?? 'family'
  // Opções com o nome exato que o filtro compara.
  const openings = useResource(true, `${group}:${version}`, () => getOpenings({ group_by: group, limit: 500 }))
  const names = [...new Set(openings.data?.openings.map((o) => o.name) ?? [])]
  if (filters.opening && !names.includes(filters.opening)) names.push(filters.opening)
  names.sort((a, b) => a.localeCompare(b))

  function searchOpponent(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const value = new FormData(event.currentTarget).get('opponent')
    onChange('opponent', String(value ?? '').trim())
  }

  const select = (name: string, label: string, value: string, options: [string, string][]) => (
    <label className="field">
      {label}
      <select value={value} onChange={(e) => onChange(name, e.target.value)}>
        {options.map(([optionValue, text]) => (
          <option key={optionValue} value={optionValue}>
            {text}
          </option>
        ))}
      </select>
    </label>
  )

  return (
    <div className="filters game-filters" role="group" aria-label="Filtros das partidas">
      {select('color', 'Cor', filters.color ?? '', [
        ['', 'As duas'],
        ['white', 'Brancas'],
        ['black', 'Pretas'],
      ])}
      {select('result', 'Resultado', filters.result ?? '', [
        ['', 'Todos'],
        ['win', 'Vitórias'],
        ['draw', 'Empates'],
        ['loss', 'Derrotas'],
      ])}
      {select('time_class', 'Controle de tempo', filters.time_class ?? '', [
        ['', 'Todos'],
        ...TIME_CLASSES.map(({ value, label }): [string, string] => [value, label]),
      ])}
      {select('analyzed', 'Análise', filters.analyzed === undefined ? '' : String(filters.analyzed), [
        ['', 'Todas'],
        ['true', 'Analisadas'],
        ['false', 'Não analisadas'],
      ])}
      {select('opening', 'Abertura', filters.opening ?? '', [
        ['', 'Todas'],
        ...names.map((name): [string, string] => [name, name]),
      ])}
      <label className="field">
        De
        <input type="date" value={filters.from ?? ''} onChange={(e) => onChange('from', e.target.value)} />
      </label>
      <label className="field">
        Até
        <input type="date" value={filters.to ?? ''} onChange={(e) => onChange('to', e.target.value)} />
      </label>
      <form className="search" onSubmit={searchOpponent}>
        <label className="field">
          Adversário
          {/* key: ao voltar no histórico ou limpar, o campo acompanha a URL. */}
          <input key={filters.opponent ?? ''} type="search" name="opponent" maxLength={50} defaultValue={filters.opponent ?? ''} />
        </label>
        <button type="submit" className="button button-secondary">
          Buscar
        </button>
      </form>
    </div>
  )
}
