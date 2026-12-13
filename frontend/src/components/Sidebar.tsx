import { Fragment, useEffect, useRef, useState } from 'react'
import { Link, NavLink, useLocation } from 'react-router'
import { getTrainingStats } from '../api/client'
import { formatCount } from '../format'
import { useMediaQuery } from '../hooks/useMediaQuery'
import { useMenuCollapsed } from '../hooks/useMenuCollapsed'
import { useResource } from '../hooks/useResource'
import { MENU_ICONS, type MenuIconName } from '../menuIcons'
import { localToday, readTrainingParams, trainingLink, type TrainingView } from '../training'
import { weekCellText, weekCells } from '../weekStreak'
import { Icon } from './Icon'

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
  icon: MenuIconName
  /** Fica na barra inferior do celular; os outros ficam no menu do usuário. */
  phone: boolean
  group: number
}

const ITEMS: NavItem[] = [
  { to: '/', label: 'Painel', icon: 'home', phone: true, group: 0 },
  { to: '/partidas', label: 'Partidas', icon: 'games', phone: true, group: 1 },
  { to: '/aberturas', label: 'Aberturas', icon: 'openings', phone: true, group: 1 },
  { to: '/treino', label: 'Treino', icon: 'train', phone: true, group: 1 },
  { to: '/dicas', label: 'Dicas', icon: 'coach', phone: false, group: 2 },
  { to: '/jogar', label: 'Jogar', icon: 'bots', phone: true, group: 2 },
]

const TRAINING_VIEWS: { view: TrainingView; label: string }[] = [
  { view: 'today', label: 'Hoje' },
  { view: 'map', label: 'Mapa de treino' },
  { view: 'stats', label: 'Estatísticas' },
]

function MenuIcon({ name }: { name: MenuIconName }) {
  return <img className="nav-icon" src={MENU_ICONS[name]} width={32} height={32} alt="" aria-hidden="true" draggable={false} />
}

function groupsOf(items: NavItem[]): NavItem[][] {
  const groups: NavItem[][] = []
  for (const item of items) {
    const last = groups.at(-1)
    if (last && last[0].group === item.group) last.push(item)
    else groups.push([item])
  }
  return groups
}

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
        {groupsOf(items).map((group, index) => (
          <Fragment key={group[0].to}>
            {index > 0 && <span className="nav-separator" aria-hidden="true" />}
            <div className="nav-group">
              {group.map((item) =>
                item.to === '/treino' && !phone && !collapsed ? (
                  <TrainingItem key={item.to} item={item} />
                ) : (
                  <NavLink key={item.to} to={item.to} end={item.to === '/'} className="nav-link" title={collapsed && !phone ? item.label : undefined}>
                    <MenuIcon name={item.icon} />
                    <span className="nav-label">{item.label}</span>
                    <Icon name="chevron-right" size={16} className="nav-arrow" />
                  </NavLink>
                ),
              )}
            </div>
          </Fragment>
        ))}
      </nav>

      {!phone && <MenuStreak enabled={streakEnabled} />}
      {phone ? <UserMenu user={user} items={overflow} /> : <UserPill user={user} />}
    </aside>
  )
}

function TrainingItem({ item }: { item: NavItem }) {
  const { pathname, search } = useLocation()
  const onTraining = pathname === item.to
  const [choice, setChoice] = useState<{ pathname: string; open: boolean } | null>(null)
  const open = choice && choice.pathname === pathname ? choice.open : onTraining
  const current = onTraining ? readTrainingParams(new URLSearchParams(search)).view : null
  return (
    <div className={onTraining ? 'nav-item nav-item-active' : 'nav-item'}>
      <div className="nav-item-row">
        <NavLink to={item.to} className="nav-link">
          <MenuIcon name={item.icon} />
          <span className="nav-label">{item.label}</span>
        </NavLink>
        <button
          type="button"
          className="nav-expand"
          aria-expanded={open}
          aria-controls={open ? 'nav-training-views' : undefined}
          aria-label={open ? 'Esconder as visões do treino' : 'Mostrar as visões do treino'}
          title={open ? 'Esconder as visões do treino' : 'Mostrar as visões do treino'}
          onClick={() => setChoice({ pathname, open: !open })}
        >
          <Icon name="chevron-right" size={16} className="nav-expand-icon" />
        </button>
      </div>
      {open && (
        <div className="nav-sub" id="nav-training-views">
          {TRAINING_VIEWS.map(({ view, label }) => (
            <Link key={view} to={trainingLink({ view })} className="nav-sublink" aria-current={current === view ? 'page' : undefined}>
              {label}
            </Link>
          ))}
        </div>
      )}
    </div>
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
  const week = weekCells(today, stats.data?.by_day ?? [])
  return (
    <div className="menu-streak">
      <img className="menu-streak-icon" src={MENU_ICONS.streak} width={32} height={32} alt="" aria-hidden="true" draggable={false} />
      <p className="menu-streak-count" title={text}>
        <strong>{days}</strong>{' '}
        <span className="menu-streak-label">{days === 1 ? 'dia seguido' : 'dias seguidos'}</span>
      </p>
      <ul className="menu-week" aria-label="Dias treinados nesta semana">
        {week.map((cell) => (
          <li key={cell.date} className={`menu-week-day${cell.trained ? ' menu-week-trained' : ''}${cell.today ? ' menu-week-today' : ''}`}>
            <span className="menu-week-box" aria-hidden="true">
              {cell.trained && <Icon name="check" size={16} />}
            </span>
            <span className="menu-week-letter" aria-hidden="true">
              {cell.letter}
            </span>
            <span className="visually-hidden">{weekCellText(cell)}</span>
          </li>
        ))}
      </ul>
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

function UserPill({ user }: { user: SidebarUser }) {
  return (
    <div className="user">
      <UserContent user={user} />
    </div>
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
                <MenuIcon name={item.icon} />
                <span className="nav-label">{item.label}</span>
              </NavLink>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
