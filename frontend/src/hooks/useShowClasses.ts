import { useCallback, useState } from 'react'

export const SHOW_CLASSES_KEY = 'treinador.mostrar-classes'

function read(): boolean {
  try {
    return window.localStorage.getItem(SHOW_CLASSES_KEY) !== 'off'
  } catch {
    return true
  }
}

export function useShowClasses(): [boolean, (value: boolean) => void] {
  const [value, setValue] = useState(read)
  const update = useCallback((next: boolean) => {
    setValue(next)
    try {
      window.localStorage.setItem(SHOW_CLASSES_KEY, next ? 'on' : 'off')
    } catch {
      return
    }
  }, [])
  return [value, update]
}
