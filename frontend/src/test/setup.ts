import '@testing-library/jest-dom/vitest'
import { cleanup, configure } from '@testing-library/react'
import { afterEach } from 'vitest'
import { ASYNC_UTIL_TIMEOUT } from './timeouts'

// As telas são grandes: com a máquina ocupada, uma busca por role passa do padrão de 1 s.
// Fica abaixo do limite de cada teste (src/test/timeouts.ts), para a falha apontar o elemento que faltou.
configure({ asyncUtilTimeout: ASYNC_UTIL_TIMEOUT })

afterEach(() => {
  cleanup()
})
