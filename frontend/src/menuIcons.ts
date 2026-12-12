import bots from './assets/icons/menu-bots.webp'
import coach from './assets/icons/menu-coach.webp'
import games from './assets/icons/menu-games.webp'
import home from './assets/icons/menu-home.webp'
import openings from './assets/icons/menu-openings.webp'
import streak from './assets/icons/menu-streak.webp'
import train from './assets/icons/menu-train.webp'

export const MENU_ICONS = { home, games, openings, train, coach, bots, streak }

export type MenuIconName = keyof typeof MENU_ICONS
