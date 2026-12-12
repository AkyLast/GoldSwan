import { useStoredFlag } from './useStoredFlag'

export const SHOW_ARROWS_KEY = 'treinador.setas'

export function useShowArrows(): [boolean, (value: boolean) => void] {
  return useStoredFlag(SHOW_ARROWS_KEY)
}
