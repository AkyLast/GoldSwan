import { useLayoutContext } from './Layout'
import { Notice } from './Notice'
import { Loading, type LoadingVariant } from './Loading'

/** Avisos comuns às páginas: carregando, servidor fora do ar e usuário não configurado. */
export function HealthNotices({ loading = 'lines' }: { loading?: LoadingVariant }) {
  const { health, retryHealth } = useLayoutContext()

  if (health.kind === 'loading') return <Loading label="Carregando…" variant={loading} />

  if (health.kind === 'forbidden') {
    return (
      <Notice title="Endereço não permitido" tone="danger">
        <p>{health.message}</p>
        <button type="button" className="button button-secondary" onClick={retryHealth}>
          Tentar de novo
        </button>
      </Notice>
    )
  }

  if (health.kind === 'unreachable') {
    return (
      <Notice title="Servidor fora do ar" tone="danger">
        <p>Não foi possível falar com o back-end. Confira se ele está rodando.</p>
        <button type="button" className="button button-secondary" onClick={retryHealth}>
          Tentar de novo
        </button>
      </Notice>
    )
  }

  if (!health.username) {
    return (
      <Notice title="Usuário não configurado">
        <p>
          Defina <code>CHESSCOM_USERNAME</code> no arquivo <code>.env</code> da raiz do projeto e
          reinicie o servidor.
        </p>
        <button type="button" className="button button-secondary" onClick={retryHealth}>
          Verificar de novo
        </button>
      </Notice>
    )
  }

  return null
}
