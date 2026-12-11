import { useCallback, useState } from 'react'

export const MENU_COLLAPSED_KEY = 'treinador.menu-recolhido'

function read(): boolean {
  try {
    return window.localStorage.getItem(MENU_COLLAPSED_KEY) === 'on'
  } catch {
    return false
  }
}

export function useMenuCollapsed(): [boolean, () => void] {
  const [collapsed, setCollapsed] = useState(read)
  const toggle = useCallback(() => {
    setCollapsed((current) => {
      const next = !current
      try {
        window.localStorage.setItem(MENU_COLLAPSED_KEY, next ? 'on' : 'off')
      } catch {
        return next
      }
      return next
    })
  }, [])
  return [collapsed, toggle]
}
