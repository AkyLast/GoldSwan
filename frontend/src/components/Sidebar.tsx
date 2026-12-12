import { useEffect, useRef, useState } from 'react'
import { NavLink, useLocation } from 'react-router'
import { getTrainingStats } from '../api/client'
import { formatCount } from '../format'
import { useMediaQuery } from '../hooks/useMediaQuery'
import { useMenuCollapsed } from '../hooks/useMenuCollapsed'
import { useResource } from '../hooks/useResource'
import { localToday } from '../training'
import { Icon, type IconName } from './Icon'

export interface SidebarUser {
  name: string
  /** Linha de apoio abaixo do nome, já formatada. */
  detail?: string
  /** Letra do avatar; sem ela aparece "?". */
  initial?: string
}

export const PHONE_QUERY = '(max-width: 640px)'

interface NavItem {
  to: string
  label: string
  icon: IconName
  /** Fica na barra inferior do celular; os outros ficam no menu do usuário. */
  phone: boolean
}

const ITEMS: NavItem[] = [
  { to: '/', label: 'Painel', icon: 'dashboard', phone: true },
  { to: '/partidas', label: 'Partidas', icon: 'list', phone: true },
  { to: '/aberturas', label: 'Aberturas', icon: 'branch', phone: true },
  { to: '/treino', label: 'Treino', icon: 'flag', phone: true },
  { to: '/dicas', label: 'Dicas', icon: 'lightbulb', phone: false },
  { to: '/jogar', label: 'Jogar', icon: 'play', phone: true },
]

export function Sidebar({ user, streakEnabled = false }: { user: SidebarUser; streakEnabled?: boolean }) {
  const phone = useMediaQuery(PHONE_QUERY)
  const [collapsed, toggle] = useMenuCollapsed()
  const items = phone ? ITEMS.filter((item) => item.phone) : ITEMS
  const overflow = ITEMS.filter((item) => !item.phone)

  return (
    <aside className={collapsed && !phone ? 'sidebar sidebar-collapsed' : 'sidebar'} aria-label="Menu e conta">
      <div className="brand">
        <span className="brand-mark" aria-hidden="true">
          T
        </span>
        <span className="brand-name">Treinador</span>
        {!phone && (
          <button
            type="button"
            className="menu-toggle"
            aria-expanded={!collapsed}
            aria-label={collapsed ? 'Expandir o menu' : 'Recolher o menu'}
            title={collapsed ? 'Expandir o menu' : 'Recolher o menu'}
            onClick={toggle}
          >
            <Icon name={collapsed ? 'chevrons-right' : 'chevrons-left'} size={16} />
          </button>
        )}
      </div>

      <nav className="nav" aria-label="Principal">
        {items.map((item) => (
          <NavLink key={item.to} to={item.to} end={item.to === '/'} className="nav-link" title={collapsed && !phone ? item.label : undefined}>
            <Icon name={item.icon} />
            <span className="nav-label">{item.label}</span>
          </NavLink>
        ))}
      </nav>

      {!phone && <MenuStreak enabled={streakEnabled} />}
      {phone ? <UserMenu user={user} items={overflow} /> : <UserPill user={user} />}
    </aside>
  )
}

function MenuStreak({ enabled }: { enabled: boolean }) {
  const today = localToday()
  const { pathname, search } = useLocation()
  const place = pathname === '/treino' ? `${pathname}${search}` : pathname
  const stats = useResource(enabled, `menu-streak:${today}:${place}`, () => getTrainingStats({ days: 30, today }))
  const days = stats.data?.streak_days
  if (typeof days !== 'number') return null
  const text = `Sequência de treino: ${formatCount(days, 'dia seguido', 'dias seguidos')}`
  return (
    <p className="menu-streak" title={text}>
      <strong>{days}</strong>{' '}
      <span className="menu-streak-label">{days === 1 ? 'dia seguido' : 'dias seguidos'}</span>
    </p>
  )
}

function UserPill({ user }: { user: SidebarUser }) {
  return (
    <div className="user">
      <UserContent user={user} />
    </div>
  )
}

function UserContent({ user }: { user: SidebarUser }) {
  return (
    <>
      <span className="user-avatar" aria-hidden="true">
        {user.initial ?? '?'}
      </span>
      <div className="user-info">
        <div className="user-name" title={user.name}>
          {user.name}
        </div>
        {user.detail && <div className="support">{user.detail}</div>}
      </div>
    </>
  )
}

function UserMenu({ user, items }: { user: SidebarUser; items: NavItem[] }) {
  const [open, setOpen] = useState(false)
  const root = useRef<HTMLDivElement>(null)
  const button = useRef<HTMLButtonElement>(null)
  const location = useLocation()
  const overflowActive = items.some((item) => location.pathname === item.to || location.pathname.startsWith(`${item.to}/`))

  useEffect(() => {
    setOpen(false)
  }, [location.pathname])

  useEffect(() => {
    if (!open) return
    function away(event: MouseEvent | TouchEvent) {
      if (root.current && !root.current.contains(event.target as Node)) setOpen(false)
    }
    document.addEventListener('mousedown', away)
    document.addEventListener('touchstart', away)
    return () => {
      document.removeEventListener('mousedown', away)
      document.removeEventListener('touchstart', away)
    }
  }, [open])

  return (
    <div
      className="user-menu"
      ref={root}
      onKeyDown={(event) => {
        if (event.key === 'Escape' && open) {
          event.stopPropagation()
          setOpen(false)
          button.current?.focus()
        }
      }}
    >
      <button
        ref={button}
        type="button"
        className={overflowActive ? 'user user-button user-button-active' : 'user user-button'}
        aria-label={[user.name, user.detail, 'mais telas e conta'].filter(Boolean).join(', ')}
        aria-expanded={open}
        aria-controls="user-menu-list"
        onClick={() => setOpen((value) => !value)}
      >
        <UserContent user={user} />
        <Icon name="chevron-right" size={16} className="user-menu-icon" />
      </button>
      {open && (
        <ul id="user-menu-list" className="user-menu-list" aria-label="Mais telas">
          {items.map((item) => (
            <li key={item.to}>
              <NavLink
                to={item.to}
                className="nav-link"
                onClick={() => {
                  setOpen(false)
                  if (location.pathname === item.to) button.current?.focus()
                }}
              >
                <Icon name={item.icon} />
                {item.label}
              </NavLink>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
