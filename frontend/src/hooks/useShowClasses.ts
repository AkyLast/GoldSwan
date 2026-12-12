import { useStoredFlag } from './useStoredFlag'

export const SHOW_CLASSES_KEY = 'treinador.mostrar-classes'

export function useShowClasses(): [boolean, (value: boolean) => void] {
  return useStoredFlag(SHOW_CLASSES_KEY)
}
