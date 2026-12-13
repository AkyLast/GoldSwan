import { useCallback, useState } from 'react'

export function useStoredFlag(key: string): [boolean, (value: boolean) => void] {
  const [value, setValue] = useState(() => {
    try {
      return window.localStorage.getItem(key) !== 'off'
    } catch {
      return true
    }
  })
  const update = useCallback(
    (next: boolean) => {
      setValue(next)
      try {
        window.localStorage.setItem(key, next ? 'on' : 'off')
      } catch {
        return
      }
    },
    [key],
  )
  return [value, update]
}
