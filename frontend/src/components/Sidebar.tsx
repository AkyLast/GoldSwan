import { NavLink } from 'react-router'

export interface SidebarUser {
  name: string
  /** Linha de apoio abaixo do nome, já formatada. */
  detail?: string
  /** Letra do avatar; sem ela aparece "?". */
  initial?: string
}

const ITEMS = [
  { to: '/', label: 'Painel', icon: 'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z' },
  { to: '/partidas', label: 'Partidas', icon: 'M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01' },
  {
    to: '/aberturas',
    label: 'Aberturas',
    icon: 'M6 3v12M6 15a3 3 0 1 0 0 6 3 3 0 0 0 0-6zM18 3a3 3 0 1 0 0 6 3 3 0 0 0 0-6zM18 9c0 6-12 3-12 6',
  },
  { to: '/treino', label: 'Treino', icon: 'M5 21V4M5 4h12l-2 4 2 4H5' },
  {
    to: '/dicas',
    label: 'Dicas',
    icon: 'M9 18h6M10 21h4M12 3a6 6 0 0 0-4 10c1 1 1 2 1 3h6c0-1 0-2 1-3a6 6 0 0 0-4-10z',
  },
  { to: '/jogar', label: 'Jogar', icon: 'M7 4l13 8-13 8z' },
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
            <svg
              width="18"
              height="18"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
              aria-hidden="true"
            >
              <path d={item.icon} />
            </svg>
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
