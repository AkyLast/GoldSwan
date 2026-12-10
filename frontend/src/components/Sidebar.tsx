import { NavLink } from 'react-router'
import { Icon, type IconName } from './Icon'

export interface SidebarUser {
  name: string
  /** Linha de apoio abaixo do nome, já formatada. */
  detail?: string
  /** Letra do avatar; sem ela aparece "?". */
  initial?: string
}

const ITEMS: { to: string; label: string; icon: IconName }[] = [
  { to: '/', label: 'Painel', icon: 'dashboard' },
  { to: '/partidas', label: 'Partidas', icon: 'list' },
  { to: '/aberturas', label: 'Aberturas', icon: 'branch' },
  { to: '/treino', label: 'Treino', icon: 'flag' },
  { to: '/dicas', label: 'Dicas', icon: 'lightbulb' },
  { to: '/jogar', label: 'Jogar', icon: 'play' },
]

export function Sidebar({ user }: { user: SidebarUser }) {
  return (
    <div className="sidebar">
      <div className="brand">
        <span className="brand-mark" aria-hidden="true">
          T
        </span>
        <span className="brand-name">Treinador</span>
      </div>

      <nav className="nav" aria-label="Principal">
        {ITEMS.map((item) => (
          // NavLink marca o item ativo com aria-current="page".
          <NavLink key={item.to} to={item.to} end={item.to === '/'} className="nav-link">
            <Icon name={item.icon} />
            {item.label}
          </NavLink>
        ))}
      </nav>

      <div className="user">
        <span className="user-avatar" aria-hidden="true">
          {user.initial ?? '?'}
        </span>
        <div className="user-info">
          <div className="user-name">{user.name}</div>
          {user.detail && <div className="support">{user.detail}</div>}
        </div>
      </div>
    </div>
  )
}
