import type { TipsStatus } from '../../api/types'
import { Card } from '../Card'
import { Disclosure } from '../Disclosure'
import { PROBLEM_HINT, PROVIDER_LABEL } from '../../tips'
import { destinationText } from './shared'

const ENV_EXAMPLE = `# Modelo no seu computador (Ollama, LM Studio...)
LLM_PROVIDER=openai_compat
LLM_BASE_URL=http://localhost:11434/v1
LLM_MODEL=nome-do-modelo

# ou a Anthropic (a chave fica só neste arquivo)
LLM_PROVIDER=anthropic
LLM_API_KEY=cole-a-sua-chave-aqui`

/** Situação do recurso: ligado ou não, para onde iria o resumo e como ligar. Nunca mostra segredo. */
export function StatusCard({ status }: { status: TipsStatus }) {
  const on = status.configured
  const label = on ? 'Ligado' : status.problem === 'disabled' || !status.problem ? 'Desligado' : 'Configuração a corrigir'
  const problem = status.problem_message ?? (status.problem ? PROBLEM_HINT[status.problem] : 'O recurso de dicas está desligado.')
  return (
    <Card title="Modelo de linguagem">
      <p className="model-line">
        <span className={on ? 'badge' : 'badge badge-neutral'}>{label}</span>
        {on && (
          <span className="badge badge-neutral">{status.destination?.local ? 'Local' : 'Fora desta máquina'}</span>
        )}
        <span className="muted">
          {on ? `${PROVIDER_LABEL[status.provider]} · ${status.model}` : problem}
        </span>
      </p>

      <Disclosure summary="Detalhes">
        {on ? (
          <dl className="facts">
            <div>
              <dt>Provedor</dt>
              <dd>{PROVIDER_LABEL[status.provider]}</dd>
            </div>
            <div>
              <dt>Modelo</dt>
              <dd>{status.model}</dd>
            </div>
            <div>
              <dt>Destino</dt>
              <dd>{destinationText(status.destination)}</dd>
            </div>
            <div>
              <dt>Chave</dt>
              <dd>
                {status.api_key_set
                  ? 'Configurada (nunca é exibida)'
                  : 'Não configurada (opcional em modelo local)'}
              </dd>
            </div>
            <div>
              <dt>Limites</dt>
              <dd>
                Até {status.limits.max_tips} dicas · {status.limits.key_positions} posições-chave ·
                espera até {status.limits.timeout_seconds} s
              </dd>
            </div>
          </dl>
        ) : (
          <>
            {status.problem !== 'insecure_base_url' && (
              <>
                <p className="muted">
                  As dicas são opcionais: o resto do app funciona sem elas. Para ligar, edite o arquivo{' '}
                  <code>.env</code> na raiz do projeto e reinicie o servidor. Exemplos:
                </p>
                <pre className="code-block" tabIndex={0} aria-label="Exemplos de configuração do .env">
                  {ENV_EXAMPLE}
                </pre>
              </>
            )}
            {status.problem === 'insecure_base_url' && (
              <p className="muted">
                Troque o endereço por https:// ou aponte para um servidor em localhost no arquivo <code>.env</code> e
                reinicie o servidor.
              </p>
            )}
            <p className="support">
              A chave fica só no <code>.env</code> do servidor: esta tela nunca a mostra nem a envia.
              Mesmo desligado, você pode conferir o resumo das suas estatísticas na aba “O que será enviado”.
            </p>
          </>
        )}
      </Disclosure>
    </Card>
  )
}
