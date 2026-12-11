import { useEffect, useRef, useState } from 'react'
import { NavLink, useLocation } from 'react-router'
import { useMediaQuery } from '../hooks/useMediaQuery'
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

export function Sidebar({ user }: { user: SidebarUser }) {
  const phone = useMediaQuery(PHONE_QUERY)
  const items = phone ? ITEMS.filter((item) => item.phone) : ITEMS
  const overflow = ITEMS.filter((item) => !item.phone)

  return (
    <div className="sidebar">
      <div className="brand">
        <span className="brand-mark" aria-hidden="true">
          T
        </span>
        <span className="brand-name">Treinador</span>
      </div>

      <nav className="nav" aria-label="Principal">
        {items.map((item) => (
          <NavLink key={item.to} to={item.to} end={item.to === '/'} className="nav-link">
            <Icon name={item.icon} />
            {item.label}
          </NavLink>
        ))}
      </nav>

      {phone ? <UserMenu user={user} items={overflow} /> : <UserPill user={user} />}
    </div>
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
        <div className="user-name">{user.name}</div>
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
        className="user user-button"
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
              <NavLink to={item.to} className="nav-link">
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
