import { useCallback, useEffect, useRef, useState } from 'react'
import { toApiError, type ApiError } from '../api/client'

interface State<T> {
  key: string
  attempt: number
  data: T | null
  error: ApiError | null
}

/**
 * Como o useResource, mas só devolve dados da `key` atual (nunca os da posição anterior).
 * Mudar `version` ou chamar `reload` busca de novo mantendo os dados na tela.
 */
export function useLiveResource<T>(
  enabled: boolean,
  key: string,
  version: number,
  load: () => Promise<T>,
) {
  const [attempt, setAttempt] = useState(0)
  const [state, setState] = useState<State<T>>({ key: '', attempt: 0, data: null, error: null })

  const loadRef = useRef(load)
  const keyRef = useRef(key)
  const sent = useRef(0)
  const applied = useRef(0)
  useEffect(() => {
    loadRef.current = load
    keyRef.current = key
  })

  useEffect(() => {
    if (!enabled) return
    const request = ++sent.current
    // Não cancela ao mudar só a versão: com o servidor lento, nada chegaria a aparecer.
    // Descarta o que é de outra consulta ou mais velho que o já mostrado.
    const accept = () => {
      if (keyRef.current !== key || request < applied.current) return false
      applied.current = request
      return true
    }
    loadRef.current().then(
      (data) => {
        if (accept()) setState({ key, attempt, data, error: null })
      },
      (error: unknown) => {
        if (!accept()) return
        // Falha numa atualização não apaga o que já está na tela.
        setState((current) =>
          current.key === key && current.data
            ? current
            : { key, attempt, data: null, error: toApiError(error) },
        )
      },
    )
  }, [enabled, key, version, attempt])

  const current = state.key === key
  const data = current ? state.data : null
  const error = current && state.attempt === attempt ? state.error : null
  const reload = useCallback(() => setAttempt((n) => n + 1), [])
  return { data, error, reload }
}
