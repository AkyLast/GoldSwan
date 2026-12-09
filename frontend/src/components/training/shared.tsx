import { Link, useLocation, useNavigate } from 'react-router'
import type { Generation, PuzzleItem } from '../../api/types'
import { COLOR_NAME } from '../../chess'
import { formatCount, formatNumber } from '../../format'
import { PHASE_LABEL, THEME_LABEL, progressText } from '../../training'
import { isGenerating, type RefreshStatus } from '../../hooks/useTrainingData'
import { Notice } from '../Notice'

/** Sem partida analisada não há puzzle: explica e leva para onde se analisa. */
export function NoAnalysis() {
  return (
    <Notice title="Você ainda não tem partidas analisadas">
      <p>
        Os puzzles nascem dos seus erros, e os erros só aparecem depois que o motor analisa as suas
        partidas. Sincronize e analise as partidas no <Link to="/">Painel</Link> e volte aqui.
      </p>
      <Link className="button button-secondary" to="/">
        Ir para o Painel
      </Link>
    </Notice>
  )
}

const ERROR_TEXT: Record<NonNullable<Generation['error']>, string> = {
  engine_not_found:
    'O Stockfish não foi encontrado. Instale-o ou informe o caminho em STOCKFISH_PATH no arquivo .env e reinicie o servidor.',
  engine_crashed:
    'O motor caiu em três partidas seguidas. A criação é retomada quando o servidor for reiniciado ou outra partida for analisada.',
  games_skipped:
    'Algumas partidas não puderam virar puzzle. Veja o registro (log) do servidor; elas são tentadas de novo no próximo início do app ou quando outra partida for analisada.',
  internal_error:
    'Houve uma falha inesperada ao criar os puzzles. O detalhe está no registro (log) do servidor; reiniciar o servidor tenta de novo.',
}

/**
 * Avisa que os puzzles ainda estão sendo feitos (ou que a criação parou). Só promete atualização
 * automática enquanto ela está acontecendo (`status.live`).
 */
export function GenerationNotice({
  generation,
  status,
}: {
  generation: Generation
  status: RefreshStatus
}) {
  if (generation.state === 'failed' && generation.error === 'games_skipped') {
    // Não é uma parada total: o que já foi criado continua valendo.
    return (
      <Notice title="Algumas partidas não viraram puzzle">
        <p>
          {formatCount(generation.skipped, 'partida não pôde virar puzzle', 'partidas não puderam virar puzzle')}{' '}
          (veja o registro do servidor). Os puzzles que já existem continuam disponíveis para treinar. As
          puladas são tentadas de novo no próximo início do app ou quando outra partida for analisada.
        </p>
      </Notice>
    )
  }
  if (generation.state === 'failed') {
    return (
      <Notice title="A criação dos puzzles parou por erro" tone="danger">
        <p>{(generation.error && ERROR_TEXT[generation.error]) ?? 'Houve um erro ao criar os puzzles.'}</p>
      </Notice>
    )
  }
  if (!isGenerating(generation) || generation.total === 0) return null
  const done = generation.total - generation.pending
  const progress = (
    <progress
      className="sync-progress"
      aria-label="Preparo dos puzzles"
      max={generation.total || 1}
      value={done}
    />
  )
  const counts = `${formatNumber(done)} de ${formatCount(generation.total, 'partida analisada', 'partidas analisadas')} já viraram puzzles.`

  if (status.stalled) {
    return (
      <Notice title="Os puzzles ainda não ficaram prontos">
        {progress}
        <p>
          {counts} A criação não avançou nas últimas consultas, e esta tela parou de atualizar sozinha.
        </p>
        <button type="button" className="button button-secondary" onClick={status.retry}>
          Verificar de novo
        </button>
      </Notice>
    )
  }
  return (
    <Notice title="Preparando seus puzzles…">
      {progress}
      <p>
        {counts}{' '}
        {status.live
          ? 'Os números abaixo são parciais e se atualizam sozinhos.'
          : 'Os números abaixo são parciais e podem estar velhos.'}
      </p>
    </Notice>
  )
}

/** Consultas falhando: os números na tela podem estar velhos. Some quando a conexão volta. */
export function ConnectionNotice({ status }: { status: RefreshStatus }) {
  if (!status.offline) return null
  return (
    <Notice title="Sem conexão com o servidor" tone="danger">
      <p>Os números abaixo podem estar desatualizados. Seguimos tentando, com intervalos cada vez maiores.</p>
      <button type="button" className="button button-secondary" onClick={status.retry}>
        Tentar de novo
      </button>
    </Notice>
  )
}

/** Avisos de topo de uma visão do treino: conexão e geração. */
export function TrainingNotices({
  generation,
  status,
}: {
  generation: Generation
  status: RefreshStatus
}) {
  return (
    <>
      <ConnectionNotice status={status} />
      <GenerationNotice generation={generation} status={status} />
    </>
  )
}

/** Há partidas analisadas e nenhum erro virou puzzle: o que dá para fazer a respeito. */
export function NoPuzzlesNotice({ errors, plain = false }: { errors?: number; plain?: boolean }) {
  const text = (
    <>
        {errors !== undefined && errors > 0
          ? `Dos ${formatCount(errors, 'erro das suas partidas', 'erros das suas partidas')}, nenhum teve um único lance melhor claro o bastante para virar puzzle.`
          : 'Nenhum erro das suas partidas teve um único lance melhor claro o bastante para virar puzzle.'}{' '}
        Dá para ajustar o rigor com <code>PUZZLE_MARGIN</code> (margem do lance único) e{' '}
        <code>PUZZLE_MIN_CLASS</code> (classe mínima do erro) no arquivo <code>.env</code>; reinicie o
        servidor para refazer os puzzles.
    </>
  )
  // Dentro de um card, sem outro card por cima.
  if (plain) return <p className="empty">{text}</p>
  return (
    <Notice title="Nenhum erro virou puzzle ainda">
      <p>{text}</p>
    </Notice>
  )
}

interface PuzzleRowProps {
  item: PuzzleItem
  today: string
  href: string
  action: string
  /** Na fila o tema fica escondido para não entregar a dica. */
  showTheme?: boolean
}

export function PuzzleRow({ item, today, href, action, showTheme = false }: PuzzleRowProps) {
  const where = [PHASE_LABEL[item.phase], item.opening?.name].filter(Boolean).join(' · ')
  return (
    <li className="puzzle-row">
      <div className="puzzle-row-main">
        <p className="puzzle-row-title">
          {showTheme && <strong>{THEME_LABEL[item.theme]} · </strong>}
          {where}
        </p>
        <p className="support">
          Você joga de {COLOR_NAME[item.color]}
          {item.move_number !== null && ` · lance ${item.move_number}`}
          {item.loss !== null && ` · perdeu ${formatNumber(item.loss)} pontos`} ·{' '}
          {progressText(item.progress, today)}
        </p>
        {item.locked && (
          <p className="support">
            <span className="badge badge-neutral">Trancado</span> Ainda não liberado na trilha; dá para
            treinar mesmo assim.
          </p>
        )}
      </div>
      <Link className="button button-secondary" to={href}>
        {action}
        <span className="visually-hidden"> (puzzle {item.id})</span>
      </Link>
    </li>
  )
}

/**
 * "← Voltar": quando veio de outra tela do app, volta no histórico (não empilha uma entrada nova);
 * numa URL aberta direto, é um link comum para `to`.
 */
export function BackLink({ to, children = '← Voltar' }: { to: string; children?: string }) {
  const location = useLocation()
  const navigate = useNavigate()
  return (
    <Link
      className="text-link"
      to={to}
      onClick={(event) => {
        if (location.key === 'default' || event.metaKey || event.ctrlKey || event.shiftKey) return
        event.preventDefault()
        navigate(-1)
      }}
    >
      {children}
    </Link>
  )
}
