import { getTipsSummary } from '../../api/client'
import type { TimeClass, TipsStatus } from '../../api/types'
import { formatCount, formatNumber } from '../../format'
import { useResource } from '../../hooks/useResource'
import { DATES_SENT, NEVER_SENT, timeClassLabel } from '../../tips'
import { Card } from '../Card'
import { Notice } from '../Notice'
import { RequestError } from '../openings/shared'
import { destinationText, NoAnalysisTips } from './shared'

/** Orçamento fixo do resumo, em tokens estimados (contrato). */
const TOKEN_BUDGET = 6000

const BLOCKS: [key: string, label: string][] = [
  ['phases', 'fases'],
  ['colors', 'cores'],
  ['themes', 'temas de puzzle'],
  ['trails', 'trilhas de treino'],
  ['openings', 'aberturas'],
  ['repertoire', 'blocos do repertório'],
  ['periods', 'períodos'],
  ['key_positions', 'posições-chave'],
]

const count = (value: unknown) => (Array.isArray(value) ? value.length : 0)

/** Auditoria: exatamente o que o provedor receberia, sem chamar o modelo. */
export function AuditView({
  enabled,
  timeClass,
  status,
  version,
}: {
  enabled: boolean
  timeClass: TimeClass | null
  status: TipsStatus
  version: number
}) {
  const result = useResource(enabled, `audit:${timeClass ?? ''}:${version}`, () =>
    getTipsSummary(timeClass ?? undefined),
  )
  const data = result.data

  if (result.error) {
    return <RequestError title="Não foi possível montar o resumo" error={result.error} onRetry={result.reload} />
  }
  if (!data) return <Notice title="Montando o resumo…" />
  if (data.empty) {
    return (
      <Card title="O que será enviado">
        <NoAnalysisTips />
      </Card>
    )
  }

  const { scope } = data.summary
  const keyPositions = count(data.summary.key_positions)
  const destination = data.destination ?? status.destination
  const userText = `${data.prompt.user_prefix}\n${JSON.stringify(data.summary, null, 2)}`

  return (
    <>
      <Card title="O que será enviado">
        <p className="muted">
          Esta é a leitura exata dos números que o modelo receberia. Conferir não envia nada: só o botão “Gerar
          dicas” fala com o provedor.
        </p>
        <dl className="facts">
          <div>
            <dt>Para onde iria</dt>
            <dd>
              {status.configured && destination
                ? `${destinationText(destination)} Modelo: ${status.model}.`
                : 'Nenhum provedor está ligado: nada sai desta máquina.'}
            </dd>
          </div>
          <div>
            <dt>Partidas consideradas</dt>
            <dd>
              {timeClassLabel(timeClass)}
              {scope?.games !== undefined &&
                ` · ${formatCount(scope.games, 'partida', 'partidas')}, ${formatNumber(scope.analyzed_games ?? 0)} analisadas`}
            </dd>
          </div>
          <div>
            <dt>Tamanho estimado</dt>
            <dd>
              <progress
                className="sync-progress"
                aria-label="Tamanho do resumo em relação ao limite"
                max={TOKEN_BUDGET}
                value={Math.min(data.estimated_tokens, TOKEN_BUDGET)}
              />{' '}
              cerca de {formatNumber(data.estimated_tokens)} tokens (limite {formatNumber(TOKEN_BUDGET)})
            </dd>
          </div>
          <div>
            <dt>Identificação (hash)</dt>
            <dd>
              <code className="hash">{data.hash}</code>
            </dd>
          </div>
          <div>
            <dt>Conteúdo</dt>
            <dd>
              {BLOCKS.map(([key, label]) => `${count(data.summary[key])} ${label}`).join(' · ')}
            </dd>
          </div>
        </dl>

        {scope?.small_sample && (
          <Notice title="Amostra pequena">
            <p>Há poucas partidas analisadas; as dicas tendem a ser menos firmes.</p>
          </Notice>
        )}
        {scope?.trimmed && (
          <Notice title="Resumo reduzido">
            <p>O resumo passou do limite de tamanho e foi cortado: posições-chave, aberturas, trilhas e temas menos relevantes ficaram de fora.</p>
          </Notice>
        )}
      </Card>

      <Card title="O que sai e o que nunca sai">
        <h3>O que sai</h3>
        <ul className="plain-list">
          <li>Contagens e médias já calculadas: erros por fase e cor, aberturas, trilhas, puzzles e períodos.</li>
          <li>Datas: {DATES_SENT}</li>
          <li>
            {keyPositions > 0
              ? `${formatCount(keyPositions, 'posição-chave', 'posições-chave')}: o tabuleiro (FEN), os lances jogado e melhor, a perda e a fase. É o item mais sensível; ajuste TIPS_KEY_POSITIONS=0 no .env para não enviar nenhum.`
              : 'Nenhuma posição de tabuleiro (TIPS_KEY_POSITIONS=0 ou sem erros graves).'}
          </li>
        </ul>
        <h3>O que nunca sai</h3>
        <ul className="plain-list">
          {NEVER_SENT.map((item) => (
            <li key={item}>{item}</li>
          ))}
        </ul>
      </Card>

      <Card title="Texto completo">
        <details>
          <summary>
            Instruções ao modelo (versão {data.prompt.version}, até {data.prompt.max_tips} dicas)
          </summary>
          <pre className="code-block" tabIndex={0} aria-label="Instruções enviadas ao modelo">
            {data.prompt.system}
          </pre>
        </details>
        <details>
          <summary>Mensagem com o resumo (JSON, formatado para leitura)</summary>
          <p className="support">
            Os mesmos dados que seguem para o modelo; aqui com quebras de linha e recuos para facilitar a leitura. O
            hash acima identifica o resumo exato.
          </p>
          <pre className="code-block" tabIndex={0} aria-label="Resumo em JSON, formatado para leitura">
            {userText}
          </pre>
        </details>
      </Card>
    </>
  )
}
