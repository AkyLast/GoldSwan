import { useCallback, useEffect, useRef, useState } from 'react'
import { getTipsStatus } from '../api/client'
import type { TipsStatus } from '../api/types'
import { useLiveResource } from './useLiveResource'
import { backoffMs, TRAINING_POLL_MS, type RefreshStatus } from './useTrainingData'

/**
 * Estado do LLM e da geração. Enquanto a geração roda, consulta de novo a cada 3 s; se uma consulta
 * falhar, segue tentando com recuo (3 s, 6 s, 12 s… até 30 s) e avisa que está sem conexão.
 */
export function useTipsStatus(enabled: boolean) {
  const [version, setVersion] = useState(0)
  const [failures, setFailures] = useState(0)
  const mounted = useRef(true)
  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
    }
  }, [])

  const load = () =>
    getTipsStatus().then(
      (data: TipsStatus) => {
        if (mounted.current) setFailures(0)
        return data
      },
      (error: unknown) => {
        if (mounted.current) setFailures((n) => n + 1)
        throw error
      },
    )
  const resource = useLiveResource(enabled, 'tips-status', version, load)

  const running = resource.data?.generation.state === 'running'
  const failing = failures > 0 && resource.data !== null

  useEffect(() => {
    if (!enabled || !resource.data || (!running && !failing)) return
    const timer = setTimeout(() => setVersion((n) => n + 1), failing ? backoffMs(failures) : TRAINING_POLL_MS)
    return () => clearTimeout(timer)
  }, [enabled, resource.data, running, failing, failures])

  const { reload } = resource
  const retry = useCallback(() => reload(), [reload])
  const refresh: RefreshStatus = { offline: failing, live: running && !failing, stalled: false, retry }
  return { ...resource, refresh }
}
