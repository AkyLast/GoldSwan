import { Outlet, useOutletContext } from 'react-router'
import { useHealth, type HealthState } from '../hooks/useHealth'
import { LoadingStatus } from './Loading'
import { Sidebar, type SidebarUser } from './Sidebar'

export interface LayoutContext {
  health: HealthState
  retryHealth: () => void
}

/** Dados do Layout para as páginas. */
export const useLayoutContext = () => useOutletContext<LayoutContext>()

export function Layout() {
  const { health, retry } = useHealth()
  const context: LayoutContext = { health, retryHealth: retry }

  return (
    <div className="app">
      <a className="skip-link" href="#conteudo">
        Pular para o conteúdo
      </a>
      <Sidebar user={sidebarUser(health)} streakEnabled={health.kind === 'ok' && Boolean(health.username)} />
      <main id="conteudo" className="content" tabIndex={-1}>
        <LoadingStatus>
          <Outlet context={context} />
        </LoadingStatus>
      </main>
    </div>
  )
}

function sidebarUser(health: HealthState): SidebarUser {
  if (health.kind === 'loading') return { name: 'Carregando…' }
  if (health.kind === 'forbidden') return { name: 'Sem acesso', detail: 'Endereço não permitido' }
  if (health.kind === 'unreachable') return { name: 'Sem conexão', detail: 'Servidor fora do ar' }
  if (!health.username) return { name: 'Sem usuário', detail: 'Informe no arquivo .env' }
  return {
    name: health.username,
    detail: 'Chess.com',
    initial: health.username.charAt(0).toUpperCase(),
  }
}
